import os
import tempfile

os.environ["DATABASE_URL"] = (
    "postgresql+psycopg://logistics_app:app_dev@127.0.0.1:5433/logistics_test"
)
os.environ["MIGRATION_DATABASE_URL"] = (
    "postgresql+psycopg://logistics_owner:owner_dev@127.0.0.1:5433/logistics_test"
)
os.environ["WORKER_DATABASE_URL"] = (
    "postgresql+psycopg://logistics_worker:worker_dev@127.0.0.1:5433/logistics_test"
)
os.environ["DOCUMENT_STORAGE_DIR"] = tempfile.mkdtemp(prefix="documents-test-")
os.environ["ENV"] = "test"
os.environ["DEMO_SHIPMENTS"] = "40"
os.environ["REQUESTS_PER_MINUTE"] = "0"  # its own test turns the limit on

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from app.config import settings  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from tests import factories  # noqa: E402
from tests.shipment_helpers import ctx  # noqa: E402, F401


@pytest.fixture(scope="session")
def migrated():
    config = Config("alembic.ini")
    command.downgrade(config, "base")
    command.upgrade(config, "head")


@pytest.fixture(autouse=True)
def clean_db(migrated):
    owner = create_engine(settings.migration_database_url)
    with owner.begin() as connection:
        connection.execute(
            text("truncate users, organizations, sessions, login_attempts restart identity cascade")
        )
    owner.dispose()


@pytest.fixture
def db_session():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def two_orgs():
    a, b = factories.make_org("Org A"), factories.make_org("Org B")
    return a, b
