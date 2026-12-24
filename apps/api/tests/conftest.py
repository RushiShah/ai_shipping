import os

os.environ["DATABASE_URL"] = "postgresql+psycopg://logistics_app:app_dev@127.0.0.1:5433/logistics_test"
os.environ["MIGRATION_DATABASE_URL"] = (
    "postgresql+psycopg://logistics_owner:owner_dev@127.0.0.1:5433/logistics_test"
)
os.environ["ENV"] = "test"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c
