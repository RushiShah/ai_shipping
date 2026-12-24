"""delay-risk findings, the sweep schedule and the worker's access to them"""

from alembic import op

revision = "0005"
down_revision = "0004"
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
ALTER TABLE shipments
    ADD COLUMN risk_level VARCHAR(10),
    ADD COLUMN risk_score INTEGER,
    ADD COLUMN risk_stale BOOLEAN DEFAULT false NOT NULL,
    ADD COLUMN risk_checked_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN risk JSONB;
CREATE INDEX ix_shipments_org_risk ON shipments (organization_id, risk_level);
CREATE TABLE risk_assessments (
    shipment_id UUID NOT NULL,
    assessed_at TIMESTAMP WITH TIME ZONE NOT NULL,
    level VARCHAR(10) NOT NULL,
    score INTEGER NOT NULL,
    confidence VARCHAR(10) NOT NULL,
    factors JSONB NOT NULL,
    window_from DATE,
    window_to DATE,
    basis JSONB NOT NULL,
    trigger VARCHAR(10) NOT NULL,
    FOREIGN KEY(shipment_id, organization_id)
        REFERENCES shipments (id, organization_id) ON DELETE CASCADE,
{_OWN}
);
CREATE INDEX ix_risk_assessments_shipment
    ON risk_assessments (organization_id, shipment_id, assessed_at);
CREATE INDEX ix_risk_assessments_shipment_id ON risk_assessments (shipment_id);
CREATE TABLE risk_settings (
    stale_hours JSONB DEFAULT '{{}}' NOT NULL,
    next_run_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    UNIQUE (organization_id),
{_OWN}
);
"""

NAMES = ("risk_assessments", "risk_settings")

WORKER_GRANTS = {
    "risk_settings": "SELECT, UPDATE",
    "risk_assessments": "SELECT, INSERT",
    "shipments": "SELECT, UPDATE (risk_level, risk_score, risk_stale, risk_checked_at, risk)",
    "shipment_events": "SELECT",
    "carriers": "SELECT",
    "carrier_services": "SELECT",
}


def upgrade() -> None:
    op.execute(TABLES)
    # The owner is bound by forced row-level security too: lift it to list the organizations.
    op.execute("ALTER TABLE organizations NO FORCE ROW LEVEL SECURITY")
    op.execute(
        "INSERT INTO risk_settings (id, organization_id) "
        "SELECT gen_random_uuid(), id FROM organizations"
    )
    op.execute("ALTER TABLE organizations FORCE ROW LEVEL SECURITY")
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
    op.execute(
        "CREATE POLICY worker_schedule ON risk_settings TO logistics_worker "
        "USING (true) WITH CHECK (true)"
    )


def downgrade() -> None:
    for table in ("shipments", "shipment_events", "carriers", "carrier_services"):
        op.execute(f"REVOKE ALL ON {table} FROM logistics_worker")
    op.execute(
        "REVOKE UPDATE (risk_level, risk_score, risk_stale, risk_checked_at, risk) "
        "ON shipments FROM logistics_worker"
    )
    for table in NAMES:
        op.execute(f"DROP TABLE IF EXISTS {table}")
    op.execute(
        "ALTER TABLE shipments DROP COLUMN risk_level, DROP COLUMN risk_score, "
        "DROP COLUMN risk_stale, DROP COLUMN risk_checked_at, DROP COLUMN risk"
    )
