import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from app.db import SessionLocal, set_context
from app.documents import samples
from app.documents.extraction import MockExtractor
from app.documents.models import Document, DocumentExtraction, DocumentJob
from app.documents.worker import process_one
from tests.document_helpers import PDF, stored_files, uploaded
from tests.helpers import API

SAMPLES_ON_DISK = Path(__file__).resolve().parents[3] / "samples" / "documents"
API_DIR = Path(__file__).resolve().parents[1]


def later(seconds: float = 1) -> datetime:
    return datetime.now(UTC) + timedelta(seconds=seconds)


def rows(ctx, model):
    with SessionLocal() as db:
        set_context(db, org_id=ctx.org.id)
        return db.scalars(select(model)).all()


def sample(ctx, name: str) -> dict:
    return uploaded(ctx, samples.build(name), name)["document"]


def state(ctx) -> Document:
    [document] = rows(ctx, Document)
    return document


def test_committed_samples_match_the_generator():
    assert len(samples.SAMPLES) == 10
    for name in samples.SAMPLES:
        assert (SAMPLES_ON_DISK / name).read_bytes() == samples.build(name), name
    assert len({samples.build(n) for n in samples.SAMPLES}) == 10


def test_a_sample_is_read_into_reviewable_data(ctx):
    sample(ctx, "matching-invoice.pdf")
    assert process_one(later()) is True
    document = state(ctx)
    assert (document.status, document.doc_type) == ("needs_review", "commercial_invoice")
    assert document.data["invoice_number"] == "INV-2026-001"
    assert document.data["items"][0]["quantity"] == 4
    [extraction] = rows(ctx, DocumentExtraction)
    assert extraction.confidence["invoice_number"] >= 0.8
    assert extraction.pages["invoice_number"] == 1
    assert rows(ctx, DocumentJob) == []
    assert process_one(later()) is False


def test_an_unknown_file_fails_at_once_with_the_reason(ctx):
    uploaded(ctx, PDF)
    process_one(later())
    document = state(ctx)
    assert document.status == "failed"
    assert document.error == "The simulated reader only understands the sample files"
    assert rows(ctx, DocumentJob) == []


def test_a_temporary_failure_waits_10s_then_succeeds(ctx):
    sample(ctx, "flaky-invoice.pdf")
    start = later()
    assert process_one(start) is True
    assert state(ctx).status == "queued"
    assert process_one(start + timedelta(seconds=9)) is False
    assert process_one(start + timedelta(seconds=10)) is True
    assert state(ctx).status == "needs_review"


def test_three_failures_end_in_failed(ctx):
    sample(ctx, "always-fails.pdf")
    start = later()
    process_one(start)
    process_one(start + timedelta(seconds=10))
    assert state(ctx).status == "queued"
    assert process_one(start + timedelta(seconds=69)) is False
    process_one(start + timedelta(seconds=70))
    document = state(ctx)
    assert document.status == "failed" and "3 attempts" in document.error
    assert rows(ctx, DocumentJob) == []


class Dies(BaseException):
    """A crash that no handler catches."""


def test_a_stale_lock_is_taken_back_and_counted(ctx):
    sample(ctx, "matching-invoice.pdf")
    start = later()

    def crash(content, attempt):
        raise Dies

    with pytest.raises(Dies):
        process_one(start, crash)
    assert state(ctx).status == "processing"
    assert process_one(start + timedelta(minutes=4)) is False
    assert process_one(start + timedelta(minutes=6)) is True
    assert state(ctx).status == "needs_review"
    assert rows(ctx, DocumentExtraction)[0].attempt == 2


def test_a_worker_that_keeps_dying_gives_up(ctx):
    sample(ctx, "matching-invoice.pdf")
    start = later()

    def crash(content, attempt):
        raise Dies

    for n in range(3):
        with pytest.raises(Dies):
            process_one(start + timedelta(minutes=6 * n), crash)
    assert process_one(start + timedelta(minutes=18), crash) is True
    assert state(ctx).status == "failed"
    assert rows(ctx, DocumentJob) == []


def test_deleting_a_document_mid_read_leaves_nothing_behind(ctx):
    document = sample(ctx, "matching-invoice.pdf")

    def delete_then_read(content, attempt):
        assert ctx.client.delete(f"{API}/documents/{document['id']}").status_code == 204
        return MockExtractor()(content, attempt)

    assert process_one(later(), delete_then_read) is True
    assert rows(ctx, Document) == [] and rows(ctx, DocumentExtraction) == []
    assert rows(ctx, DocumentJob) == []


def test_a_slow_worker_cannot_overwrite_a_newer_attempt(ctx):
    sample(ctx, "matching-invoice.pdf")
    start = later()

    def broken(content, attempt):
        raise RuntimeError("temporary")

    def overtaken(content, attempt):
        process_one(start + timedelta(minutes=6), broken)
        return MockExtractor()(content, attempt)

    process_one(start, overtaken)
    assert state(ctx).status == "queued"
    assert rows(ctx, DocumentExtraction) == []
    assert rows(ctx, DocumentJob)[0].attempts == 2


def test_a_missing_stored_file_fails_cleanly(ctx):
    sample(ctx, "matching-invoice.pdf")
    for path in stored_files():
        path.unlink()
    process_one(later())
    assert state(ctx).status == "failed"
    assert state(ctx).error == "The stored file could not be found"


def test_the_worker_works_in_a_process_of_its_own(ctx):
    """The API is not loaded there, so the worker must register every table it touches."""
    sample(ctx, "matching-invoice.pdf")
    run = "from app.documents.worker import process_one; assert process_one()"
    done = subprocess.run(
        [sys.executable, "-c", run], cwd=API_DIR, capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stderr[-2000:]
    assert state(ctx).status == "needs_review"


def test_a_failure_is_logged_without_document_contents(ctx, caplog):
    document = sample(ctx, "matching-invoice.pdf")

    def fail(content, attempt):
        secret = " ".join(["Western", "Pumps"])  # not spelled out in this source line
        raise RuntimeError(f"insert failed for seller {secret}")

    process_one(later(), fail)
    assert document["id"] in caplog.text and "RuntimeError" in caplog.text
    assert "Western Pumps" not in caplog.text
