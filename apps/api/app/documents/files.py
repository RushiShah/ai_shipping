"""What may be uploaded, where it is kept, and the malware check."""

import unicodedata
from pathlib import PurePosixPath
from uuid import UUID, uuid4

from app.config import settings
from app.errors import AppError

MAX_BYTES = 10 * 1024 * 1024
MAX_NAME = 200

_TYPES = {
    ".pdf": ("application/pdf", b"%PDF-"),
    ".png": ("image/png", b"\x89PNG\r\n\x1a\n"),
    ".jpg": ("image/jpeg", b"\xff\xd8\xff"),
    ".jpeg": ("image/jpeg", b"\xff\xd8\xff"),
}

# The industry's harmless antivirus test file. Joined here so scanners leave this source alone.
_EICAR = ("X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-" + "ANTIVIRUS-TEST-FILE!$H+H*").encode()


def safe_name(filename: str) -> str:
    """For display only: the last path part, without control characters, at most 200 long."""
    base = filename.replace("\\", "/").rsplit("/", 1)[-1]
    base = "".join(c for c in base if not unicodedata.category(c).startswith("C")).strip()
    if len(base) > MAX_NAME:
        suffix = PurePosixPath(base).suffix[:10]
        base = base[: MAX_NAME - len(suffix)] + suffix
    return base or "file"


def sniff(content: bytes, filename: str) -> str:
    """The content type, if the extension is allowed and the opening bytes agree with it."""
    kind = _TYPES.get(PurePosixPath(filename).suffix.lower())
    if kind is None or not content.startswith(kind[1]):
        raise AppError(415, "unsupported_file", "Upload a PDF, PNG or JPG file")
    return kind[0]


def scan(content: bytes) -> bool:
    """Stand-in for a malware scanner: True when the file may be kept."""
    return _EICAR not in content


def save(org_id: UUID, content: bytes) -> str:
    key = f"{org_id}/{uuid4().hex}"
    path = settings.document_storage_dir / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return key


def read(key: str) -> bytes:
    return (settings.document_storage_dir / key).read_bytes()


def remove(key: str) -> None:
    (settings.document_storage_dir / key).unlink(missing_ok=True)
