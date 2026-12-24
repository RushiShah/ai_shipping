from alembic import context
from sqlalchemy import create_engine

import app.audit.models  # noqa: F401
import app.carriers.models  # noqa: F401
import app.documents.models  # noqa: F401
import app.identity.models  # noqa: F401
import app.shipments.models  # noqa: F401
import app.tracking.models  # noqa: F401
from app.config import settings
from app.db import Base

engine = create_engine(settings.migration_database_url)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
