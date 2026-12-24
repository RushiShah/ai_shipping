"""Reading a document. The mock stands in until a real extraction service is connected."""

from dataclasses import dataclass
from functools import cache
from hashlib import sha256

from app.documents import samples


class Unreadable(Exception):
    """No point trying again. The message is shown to the user."""


@dataclass
class Extraction:
    doc_type: str
    data: dict
    confidence: dict[str, float]  # by field path
    pages: dict[str, int]


@cache
def _known() -> dict[str, str]:
    return {sha256(samples.build(name)).hexdigest(): name for name in samples.SAMPLES}


def _paths(data: dict) -> list[str]:
    found = []
    for name, value in data.items():
        if isinstance(value, list):
            found += [
                f"{name}.{row['id']}.{key}"
                for row in value
                for key, cell in row.items()
                if key != "id" and cell is not None
            ]
        elif value is not None:
            found.append(name)
    return found


class MockExtractor:
    """Recognises the sample files by their hash and returns what was prepared for each."""

    name = "mock"

    def __call__(self, content: bytes, attempt: int) -> Extraction:
        filename = _known().get(sha256(content).hexdigest())
        if filename is None:
            raise Unreadable("The simulated reader only understands the sample files")
        sample = samples.SAMPLES[filename]
        if sample.fails == "always" or (sample.fails == "once" and attempt == 1):
            raise RuntimeError("simulated temporary failure")
        paths = _paths(sample.data)
        return Extraction(
            doc_type=sample.doc_type,
            data=sample.data,
            confidence={p: sample.low.get(p, 0.97) for p in paths},
            pages=dict.fromkeys(paths, 1),
        )
