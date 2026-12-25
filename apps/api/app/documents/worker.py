"""The background worker: reads queued documents and sweeps for delay risk.
Run with `python -m app.documents.worker`.

Connects as `logistics_worker`, which sees job ids across organizations and nothing else until
it takes on the organization of one job. Rows are always locked document first, then job.
"""

import logging
import threading
import time
import traceback
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import create_engine, or_, select
from sqlalchemy.orm import Session, sessionmaker

from app import all_models  # noqa: F401
from app.config import settings
from app.db import set_context
from app.documents import fields, files, samples
from app.documents.extraction import Extraction, MockExtractor, Unreadable
from app.documents.models import Document, DocumentExtraction, DocumentJob
from app.logging import JsonFormatter
from app.risk.sweep import sweep_one

MAX_ATTEMPTS = 3
ERROR_PAUSE = 5.0
STALE = timedelta(minutes=5)
GAVE_UP = f"Reading failed after {MAX_ATTEMPTS} attempts. You can retry or enter it by hand"
NOT_FREIGHT = "This file is not a freight invoice. Upload it under Documents"
IS_FREIGHT = "This is a freight invoice. Upload it under Freight invoices"

# Database errors must not carry the values being saved into the logs.
engine = create_engine(settings.worker_database_url, pool_pre_ping=True, hide_parameters=True)
WorkerSession = sessionmaker(engine, expire_on_commit=False)
log = logging.getLogger("app.worker")

Extractor = Callable[[bytes, int], Extraction]


def _claim(now: datetime) -> DocumentJob | None:
    with WorkerSession() as db:
        job = db.scalar(
            select(DocumentJob)
            .where(
                DocumentJob.run_after <= now,
                or_(DocumentJob.locked_at.is_(None), DocumentJob.locked_at < now - STALE),
            )
            .order_by(DocumentJob.run_after)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if job is not None:
            job.locked_at = now
            job.attempts += 1
            db.commit()
        return job


def _lock(db: Session, claimed: DocumentJob) -> tuple[Document, DocumentJob] | None:
    """The document and job, if this attempt still owns them."""
    set_context(db, org_id=claimed.organization_id)
    document = db.scalar(
        select(Document).where(Document.id == claimed.document_id).with_for_update()
    )
    job = db.scalar(
        select(DocumentJob)
        .where(DocumentJob.id == claimed.id, DocumentJob.attempts == claimed.attempts)
        .with_for_update()
    )
    return (document, job) if document and job else None


def _fail(db: Session, document: Document, job: DocumentJob, reason: str) -> None:
    document.status, document.error = "failed", reason
    document.version += 1
    db.delete(job)


def _start(claimed: DocumentJob) -> str | None:
    """Mark the document as being read. Returns its storage key, or None to stop here."""
    with WorkerSession() as db:
        held = _lock(db, claimed)
        if held is None:
            return None
        document, job = held
        if claimed.attempts > MAX_ATTEMPTS:  # every earlier attempt died without reporting
            _fail(db, document, job, GAVE_UP)
            db.commit()
            return None
        document.status = "processing"
        db.commit()
        return document.storage_key


def _save(claimed: DocumentJob, result: Extraction) -> None:
    with WorkerSession() as db:
        held = _lock(db, claimed)
        if held is None:
            return  # deleted, or a newer attempt took over
        document, job = held
        # A freight invoice has its own screens; the file cannot change sides.
        if (document.set_id is None) != (result.doc_type == samples.FREIGHT):
            _fail(db, document, job, NOT_FREIGHT if document.set_id is None else IS_FREIGHT)
            db.commit()
            return
        data = fields.clean(result.doc_type, result.data)
        db.add(
            DocumentExtraction(
                organization_id=claimed.organization_id,
                document_id=document.id,
                attempt=claimed.attempts,
                extractor=MockExtractor.name,
                doc_type=result.doc_type,
                data=result.data,
                confidence=result.confidence,
                pages=result.pages,
            )
        )
        document.status, document.doc_type = "needs_review", result.doc_type
        document.data, document.checked, document.error = data, [], None
        document.shelved = {}
        document.version += 1
        db.delete(job)
        db.commit()


def _report_failure(claimed: DocumentJob, now: datetime, reason: str | None) -> None:
    """`reason` is set when retrying cannot help."""
    with WorkerSession() as db:
        held = _lock(db, claimed)
        if held is None:
            return
        document, job = held
        if reason or claimed.attempts >= MAX_ATTEMPTS:
            _fail(db, document, job, reason or GAVE_UP)
        else:
            delays = settings.document_retry_delays
            wait = delays[min(claimed.attempts, len(delays)) - 1]
            job.locked_at, job.run_after = None, now + timedelta(seconds=wait)
            document.status = "queued"
        db.commit()


def _log_failure(what: str, error: Exception) -> None:
    """Where it failed, never the message: database and parser errors quote document contents."""
    where = "".join(traceback.format_tb(error.__traceback__))
    log.error("%s: %s\n%s", what, type(error).__name__, where)


def process_one(now: datetime | None = None, extractor: Extractor | None = None) -> bool:
    """Handle one due job. False when there was nothing to do."""
    now = now or datetime.now(UTC)
    claimed = _claim(now)
    if claimed is None:
        return False
    key = _start(claimed)
    if key is None:
        return True
    reference: UUID = claimed.document_id
    try:
        result = (extractor or MockExtractor())(files.read(key), claimed.attempts)
        _save(claimed, result)
    except Unreadable as error:
        _report_failure(claimed, now, str(error))
    except FileNotFoundError:
        _report_failure(claimed, now, "The stored file could not be found")
    except Exception as error:
        _log_failure(f"reading document {reference} failed", error)
        _report_failure(claimed, now, None)
    return True


def run_once() -> bool:
    """Handle one document. False when idle or after an error."""
    try:
        return process_one()
    except Exception as error:
        _log_failure("worker error", error)
        time.sleep(ERROR_PAUSE)
        return False


def _sweep_until(stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            if not sweep_one(WorkerSession):
                stop.wait(1)
        except Exception as error:
            _log_failure("sweep error", error)
            stop.wait(ERROR_PAUSE)


def start_sweeper(stop: threading.Event) -> threading.Thread:
    """Sweep on a thread of its own: a large organization takes minutes, and documents
    must not wait for it."""
    thread = threading.Thread(target=_sweep_until, args=(stop,), name="risk-sweep", daemon=True)
    thread.start()
    return thread


def main() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("app")
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)
    log.info("worker ready")
    start_sweeper(threading.Event())
    while True:
        if not run_once():
            time.sleep(1)


if __name__ == "__main__":
    main()
