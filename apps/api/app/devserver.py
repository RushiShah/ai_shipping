"""The API and the document worker together, for local use: `python -m app.devserver`."""

import argparse
import subprocess
import sys

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    port = parser.parse_args().port
    worker = subprocess.Popen([sys.executable, "-m", "app.documents.worker"])
    try:
        uvicorn.run("app.main:app", port=port)
    finally:
        worker.terminate()


if __name__ == "__main__":
    main()
