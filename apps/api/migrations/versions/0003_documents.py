"""documents, the reading queue and the worker's restricted access"""

from alembic import op
from sqlalchemy import text

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

_OWN = """
    id UUID NOT NULL,
    organization_id UUID NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (id, organization_id),
    FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE
"""
_CHILD = f"""
    document_id UUID NOT NULL,
    FOREIGN KEY(document_id, organization_id)
        REFERENCES documents (id, organization_id) ON DELETE CASCADE,
{_OWN}
"""

TABLES = f"""
CREATE TABLE document_sets (
    project_id UUID NOT NULL,
    shipment_id UUID,
    link_kind VARCHAR(10),
    created_by UUID,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    FOREIGN KEY(project_id, organization_id)
        REFERENCES projects (id, organization_id) ON DELETE CASCADE,
    -- Only the shipment column is cleared: the organization must survive.
    FOREIGN KEY(shipment_id, organization_id)
        REFERENCES shipments (id, organization_id) ON DELETE SET NULL (shipment_id),
{_OWN}
);
CREATE TABLE documents (
    set_id UUID NOT NULL,
    filename VARCHAR(200) NOT NULL,
    content_type VARCHAR(50) NOT NULL,
    size_bytes INTEGER NOT NULL,
    sha256 VARCHAR(64) NOT NULL,
    storage_key VARCHAR(100) NOT NULL,
    status VARCHAR(20) DEFAULT 'queued' NOT NULL,
    doc_type VARCHAR(30),
    error VARCHAR(300),
    data JSONB,
    checked JSONB DEFAULT '[]' NOT NULL,
    version INTEGER DEFAULT 1 NOT NULL,
    uploaded_by UUID,
    uploaded_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    confirmed_by UUID,
    confirmed_at TIMESTAMP WITH TIME ZONE,
    FOREIGN KEY(set_id, organization_id)
        REFERENCES document_sets (id, organization_id) ON DELETE CASCADE,
{_OWN}
);
CREATE INDEX ix_documents_set ON documents (organization_id, set_id);
CREATE INDEX ix_documents_hash ON documents (organization_id, sha256);
CREATE TABLE document_extractions (
    attempt INTEGER NOT NULL,
    extractor VARCHAR(30) NOT NULL,
    doc_type VARCHAR(30) NOT NULL,
    data JSONB NOT NULL,
    confidence JSONB NOT NULL,
    pages JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
{_CHILD}
);
CREATE TABLE document_changes (
    path VARCHAR(100) NOT NULL,
    old TEXT,
    new TEXT,
    changed_by UUID,
    changed_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
{_CHILD}
);
CREATE TABLE document_jobs (
    attempts INTEGER DEFAULT 0 NOT NULL,
    run_after TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    locked_at TIMESTAMP WITH TIME ZONE,
    UNIQUE (document_id),
{_CHILD}
);
"""

NAMES = (
    "document_sets",
    "documents",
    "document_extractions",
    "document_changes",
    "document_jobs",
)

WORKER_GRANTS = {
    "documents": "SELECT, UPDATE",
    "document_sets": "SELECT",
    "document_extractions": "SELECT, INSERT",
    "document_jobs": "SELECT, UPDATE, DELETE",
}

ADDED = {
    "org_admin": ("view", "create", "update", "delete"),
    "ops_manager": ("view", "create", "update", "delete"),
    "operator": ("view", "create", "update"),
    "compliance": ("view", "create", "update"),
    "finance": ("view",),
    "viewer": ("view",),
}

_NEEDS_ROLE = (
    "The database role logistics_worker is missing. Create it once, as a superuser:\n"
    "  docker compose exec postgres psql -U postgres -c "
    "\"CREATE ROLE logistics_worker LOGIN PASSWORD 'worker_dev' NOSUPERUSER NOBYPASSRLS\""
)


def upgrade() -> None:
    found = op.get_bind().execute(text("select 1 from pg_roles where rolname = 'logistics_worker'"))
    if found.first() is None:
        raise RuntimeError(_NEEDS_ROLE)
    op.execute(TABLES)
    for table in NAMES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            "USING (organization_id = app_current_org()) "
            "WITH CHECK (organization_id = app_current_org())"
        )
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO logistics_app")
    op.execute("GRANT USAGE ON SCHEMA public TO logistics_worker")
    for table, rights in WORKER_GRANTS.items():
        op.execute(f"GRANT {rights} ON {table} TO logistics_worker")
    op.execute(
        "CREATE POLICY worker_queue ON document_jobs TO logistics_worker "
        "USING (true) WITH CHECK (true)"
    )
    _grant_to_existing_roles()


def _grant_to_existing_roles() -> None:
    # The owner is bound by forced row-level security too: lift it for this one statement.
    tables = ("roles", "role_permissions")
    for table in tables:
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
    for template, actions in ADDED.items():
        for action in actions:
            op.execute(
                "INSERT INTO role_permissions (role_id, organization_id, permission) "
                f"SELECT id, organization_id, 'documents:{action}' FROM roles "
                f"WHERE template_key = '{template}' ON CONFLICT DO NOTHING"
            )
    for table in tables:
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    for table in reversed(NAMES):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    op.execute("DELETE FROM role_permissions WHERE permission LIKE 'documents:%'")
