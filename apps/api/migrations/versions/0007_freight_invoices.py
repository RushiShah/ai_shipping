"""freight invoices: documents without a set, checks, review"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

_OWN = """
    id UUID NOT NULL,
    organization_id UUID NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (id, organization_id),
    FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE
"""

_OF_INVOICE = f"""
    invoice_id UUID NOT NULL,
    FOREIGN KEY(invoice_id, organization_id)
        REFERENCES freight_invoices (id, organization_id) ON DELETE CASCADE,
{_OWN}
"""

TABLES = f"""
ALTER TABLE documents ALTER COLUMN set_id DROP NOT NULL;
ALTER TABLE documents ADD CONSTRAINT ck_documents_set
    CHECK ((set_id IS NULL) = (doc_type IS NOT DISTINCT FROM 'freight_invoice'));
ALTER TABLE shipment_costs ADD COLUMN source VARCHAR(10) DEFAULT 'manual' NOT NULL;
CREATE TABLE freight_invoices (
    document_id UUID NOT NULL UNIQUE,
    carrier_id UUID NOT NULL,
    invoice_number VARCHAR NOT NULL,
    number_key VARCHAR NOT NULL,
    carrier_name VARCHAR NOT NULL,
    invoice_date DATE NOT NULL,
    currency VARCHAR(3) NOT NULL,
    tax NUMERIC(14, 2),
    total NUMERIC(14, 2) NOT NULL,
    status VARCHAR(12) NOT NULL,
    version INTEGER NOT NULL,
    run INTEGER NOT NULL,
    recommendation VARCHAR(10),
    recommendation_note VARCHAR,
    recommended_by UUID,
    recommended_at TIMESTAMP WITH TIME ZONE,
    returned_note VARCHAR,
    decided_by UUID,
    decided_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    FOREIGN KEY(document_id, organization_id)
        REFERENCES documents (id, organization_id) ON DELETE CASCADE,
    FOREIGN KEY(carrier_id, organization_id) REFERENCES carriers (id, organization_id),
{_OWN}
);
CREATE INDEX ix_freight_invoices_number
    ON freight_invoices (organization_id, carrier_id, number_key);
CREATE TABLE freight_sections (
    row_id VARCHAR NOT NULL,
    position INTEGER NOT NULL,
    tracking_number VARCHAR,
    reference VARCHAR,
    billed_kg NUMERIC,
    shipment_id UUID,
    manual BOOLEAN NOT NULL,
    problem VARCHAR(10),
    expected NUMERIC(14, 2),
    FOREIGN KEY(shipment_id, organization_id) REFERENCES shipments (id, organization_id),
{_OF_INVOICE}
);
CREATE TABLE freight_lines (
    section_id UUID,
    row_id VARCHAR NOT NULL,
    position INTEGER NOT NULL,
    name VARCHAR NOT NULL,
    charge_key VARCHAR NOT NULL,
    kind VARCHAR(10) NOT NULL,
    amount NUMERIC(14, 2) NOT NULL,
    FOREIGN KEY(section_id, organization_id)
        REFERENCES freight_sections (id, organization_id) ON DELETE CASCADE,
{_OF_INVOICE}
);
CREATE TABLE freight_flags (
    run INTEGER NOT NULL,
    position INTEGER NOT NULL,
    kind VARCHAR(20) NOT NULL,
    section_row VARCHAR,
    line_row VARCHAR,
    shipment_id UUID,
    billed NUMERIC,
    expected NUMERIC,
    price_id UUID,
    message VARCHAR NOT NULL,
    judgement VARCHAR(10),
    note VARCHAR,
    judged_by UUID,
    judged_at TIMESTAMP WITH TIME ZONE,
{_OF_INVOICE}
);
CREATE TABLE freight_actions (
    user_id UUID,
    action VARCHAR(12) NOT NULL,
    note VARCHAR,
    at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
{_OF_INVOICE}
);
CREATE INDEX ix_freight_sections_invoice_id ON freight_sections (invoice_id);
CREATE INDEX ix_freight_sections_shipment_id ON freight_sections (shipment_id);
CREATE INDEX ix_freight_lines_invoice_id ON freight_lines (invoice_id);
CREATE INDEX ix_freight_flags_invoice_id ON freight_flags (invoice_id);
CREATE INDEX ix_freight_actions_invoice_id ON freight_actions (invoice_id);
"""

NAMES = (
    "freight_actions",
    "freight_flags",
    "freight_lines",
    "freight_sections",
    "freight_invoices",
)

GRANTED = {
    "org_admin": ("view", "create", "update", "approve"),
    "finance": ("view", "create", "update"),
    "ops_manager": ("view",),
}


def _unforced(statements: list[str]) -> None:
    """Change every organization's roles: the owner is bound by forced row-level security."""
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
    _unforced(
        [
            "INSERT INTO role_permissions (role_id, organization_id, permission) "
            f"SELECT id, organization_id, 'invoices:{action}' FROM roles "
            f"WHERE template_key = '{template}' ON CONFLICT DO NOTHING"
            for template, actions in GRANTED.items()
            for action in actions
        ]
    )


def downgrade() -> None:
    _unforced(["DELETE FROM role_permissions WHERE permission LIKE 'invoices:%'"])
    for table in NAMES:
        op.execute(f"DROP TABLE IF EXISTS {table}")
    op.execute("ALTER TABLE documents NO FORCE ROW LEVEL SECURITY")
    op.execute("DELETE FROM documents WHERE set_id IS NULL")
    op.execute("ALTER TABLE documents FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE documents DROP CONSTRAINT ck_documents_set")
    op.execute("ALTER TABLE documents ALTER COLUMN set_id SET NOT NULL")
    op.execute("ALTER TABLE shipment_costs DROP COLUMN source")
