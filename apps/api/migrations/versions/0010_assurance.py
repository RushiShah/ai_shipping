"""compliance reviews, report history, procedure articles and the escalation policy"""

from alembic import op

revision = "0010"
down_revision = "0009"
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
CREATE TABLE compliance_reviews (
    shipment_id UUID NOT NULL,
    status VARCHAR(16) NOT NULL,
    note VARCHAR(1000) DEFAULT '' NOT NULL,
    reviewed_by UUID NOT NULL,
    reviewed_at TIMESTAMP WITH TIME ZONE NOT NULL,
    shipment_version INTEGER NOT NULL,
    rules_version VARCHAR(20) NOT NULL,
    findings JSONB NOT NULL,
    UNIQUE (shipment_id),
    FOREIGN KEY(shipment_id, organization_id)
        REFERENCES shipments (id, organization_id) ON DELETE CASCADE,
{_OWN}
);
CREATE TABLE report_runs (
    kind VARCHAR(20) NOT NULL,
    format VARCHAR(5) NOT NULL,
    filters JSONB NOT NULL,
    row_count INTEGER NOT NULL,
    user_id UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
{_OWN}
);
CREATE INDEX ix_report_runs_user ON report_runs (organization_id, user_id, created_at);
CREATE TABLE knowledge_articles (
    title VARCHAR(200) NOT NULL,
    category VARCHAR(50) DEFAULT '' NOT NULL,
    body VARCHAR(20000) NOT NULL,
    status VARCHAR(10) NOT NULL,
    version INTEGER NOT NULL,
    updated_by UUID,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    approved_by UUID,
    approved_at TIMESTAMP WITH TIME ZONE,
    search TSVECTOR GENERATED ALWAYS AS (
        setweight(to_tsvector('english', title), 'A')
        || setweight(to_tsvector('english', category), 'B')
        || setweight(to_tsvector('english', body), 'C')
    ) STORED,
{_OWN}
);
CREATE INDEX ix_knowledge_search ON knowledge_articles USING GIN (search);
CREATE TABLE automation_settings (
    escalate_overdue BOOLEAN DEFAULT false NOT NULL,
    updated_by UUID,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    UNIQUE (organization_id),
{_OWN}
);
"""

NAMES = ("compliance_reviews", "report_runs", "knowledge_articles", "automation_settings")

# The escalation policy runs in the worker: it may change a case and must say that it did.
WORKER_GRANTS = {
    "automation_settings": "SELECT",
    "shipment_exceptions": "UPDATE",
    "audit_logs": "INSERT, SELECT (created_at)",
}

_VIEW = ("compliance:view", "knowledge:view")
GRANTED = {
    "org_admin": (
        *_VIEW, "compliance:review", "reports:export", "knowledge:edit", "knowledge:approve",
        "automation:manage",
    ),
    "ops_manager": (*_VIEW, "reports:export", "knowledge:edit"),
    "operator": (*_VIEW, "reports:export"),
    "finance": (*_VIEW, "reports:export"),
    "compliance": (
        *_VIEW, "compliance:review", "reports:export", "knowledge:edit", "knowledge:approve",
    ),
    "viewer": _VIEW,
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
    modules = ("compliance", "reports", "knowledge", "automation")
    _unforced([f"DELETE FROM role_permissions WHERE permission LIKE '{m}:%'" for m in modules])
    op.execute("REVOKE UPDATE ON shipment_exceptions FROM logistics_worker")
    op.execute("REVOKE ALL ON audit_logs FROM logistics_worker")
    for table in NAMES:
        op.execute(f"DROP TABLE IF EXISTS {table}")
