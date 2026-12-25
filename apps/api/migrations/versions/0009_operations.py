"""exceptions, their history, and action requests with approval"""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

_OWN = """
    id UUID NOT NULL,
    organization_id UUID NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (id, organization_id),
    FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE
"""

TABLES = f"""
CREATE TABLE shipment_exceptions (
    category VARCHAR(30) NOT NULL,
    severity VARCHAR(10) NOT NULL,
    status VARCHAR(12) NOT NULL,
    title VARCHAR(200) NOT NULL,
    detail VARCHAR(2000) DEFAULT '' NOT NULL,
    owner_id UUID,
    due_at TIMESTAMP WITH TIME ZONE NOT NULL,
    project_id UUID,
    shipment_id UUID,
    invoice_document_id UUID,
    document_set_id UUID,
    source VARCHAR(12) NOT NULL,
    dedupe_key VARCHAR(100),
    resolution VARCHAR(2000),
    opened_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    resolved_at TIMESTAMP WITH TIME ZONE,
    version INTEGER NOT NULL,
    FOREIGN KEY(shipment_id, organization_id)
        REFERENCES shipments (id, organization_id) ON DELETE CASCADE,
    FOREIGN KEY(project_id, organization_id) REFERENCES projects (id, organization_id),
    FOREIGN KEY(invoice_document_id, organization_id)
        REFERENCES documents (id, organization_id) ON DELETE CASCADE,
    FOREIGN KEY(document_set_id, organization_id)
        REFERENCES document_sets (id, organization_id) ON DELETE CASCADE,
{_OWN}
);
CREATE INDEX ix_exceptions_status ON shipment_exceptions (organization_id, status, due_at);
CREATE UNIQUE INDEX uq_exceptions_open_problem ON shipment_exceptions (organization_id, dedupe_key)
    WHERE resolved_at IS NULL AND dedupe_key IS NOT NULL;
CREATE TABLE exception_events (
    exception_id UUID NOT NULL,
    kind VARCHAR(12) NOT NULL,
    text VARCHAR(2000) NOT NULL,
    user_id UUID,
    at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
    FOREIGN KEY(exception_id, organization_id)
        REFERENCES shipment_exceptions (id, organization_id) ON DELETE CASCADE,
{_OWN}
);
CREATE INDEX ix_exception_events_exception_id ON exception_events (exception_id);
CREATE TABLE action_requests (
    action VARCHAR(30) NOT NULL,
    subject_id UUID NOT NULL,
    subject_label VARCHAR(200) NOT NULL,
    subject_version INTEGER NOT NULL,
    project_id UUID,
    args JSONB NOT NULL,
    preview JSONB NOT NULL,
    reason VARCHAR(1000) NOT NULL,
    status VARCHAR(10) NOT NULL,
    requested_by UUID NOT NULL,
    requested_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    decided_by UUID,
    decided_at TIMESTAMP WITH TIME ZONE,
    decision_note VARCHAR(1000) DEFAULT '' NOT NULL,
    executed_at TIMESTAMP WITH TIME ZONE,
    result JSONB,
    error VARCHAR(300),
{_OWN}
);
CREATE INDEX ix_action_requests_status ON action_requests (organization_id, status, requested_at);
CREATE UNIQUE INDEX uq_action_requests_pending
    ON action_requests (organization_id, action, subject_id) WHERE status = 'pending';
"""

NAMES = ("action_requests", "exception_events", "shipment_exceptions")

# Detection runs in the worker: it reads the records and only ever adds cases.
WORKER_GRANTS = {
    "shipment_exceptions": "SELECT, INSERT",
    "exception_events": "SELECT, INSERT",
    "freight_invoices": "SELECT",
}

GRANTED = {
    "org_admin": (
        "exceptions:view", "exceptions:create", "exceptions:update",
        "approvals:view", "approvals:decide",
    ),
    "ops_manager": (
        "exceptions:view", "exceptions:create", "exceptions:update",
        "approvals:view", "approvals:decide",
    ),
    "operator": (
        "exceptions:view", "exceptions:create", "exceptions:update", "approvals:view",
    ),
    "finance": (
        "exceptions:view", "exceptions:create", "exceptions:update", "approvals:view",
    ),
    "compliance": (
        "exceptions:view", "exceptions:create", "exceptions:update", "approvals:view",
    ),
    "viewer": ("exceptions:view",),
}  # fmt: skip


def _unforced(statements: list[str]) -> None:
    for table in ("roles", "role_permissions"):
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
    for statement in statements:
        op.execute(statement)
    for table in ("roles", "role_permissions"):
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")


def upgrade() -> None:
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
    for table, rights in WORKER_GRANTS.items():
        op.execute(f"GRANT {rights} ON {table} TO logistics_worker")
    _unforced(
        [
            "INSERT INTO role_permissions (role_id, organization_id, permission) "
            f"SELECT id, organization_id, '{permission}' FROM roles "
            f"WHERE template_key = '{template}'"
            for template, permissions in GRANTED.items()
            for permission in permissions
        ]
    )


def downgrade() -> None:
    _unforced(
        [
            "DELETE FROM role_permissions "
            "WHERE permission LIKE 'exceptions:%' OR permission LIKE 'approvals:%'"
        ]
    )
    op.execute("REVOKE ALL ON freight_invoices FROM logistics_worker")
    for table in NAMES:
        op.execute(f"DROP TABLE IF EXISTS {table}")
