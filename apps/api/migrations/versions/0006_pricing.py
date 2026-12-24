"""rate cards and saved shipment prices"""

from alembic import op

revision = "0006"
down_revision = "0005"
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
ALTER TABLE carrier_services ADD COLUMN is_active BOOLEAN DEFAULT true NOT NULL;
CREATE TABLE rate_cards (
    carrier_service_id UUID NOT NULL,
    origin_country VARCHAR(2) NOT NULL,
    destination_country VARCHAR(2) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    valid_from DATE NOT NULL,
    valid_to DATE NOT NULL,
    minimum_charge NUMERIC(14, 2) NOT NULL,
    divisor INTEGER NOT NULL,
    bands JSONB NOT NULL,
    surcharges JSONB NOT NULL,
    data_origin VARCHAR(10) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    FOREIGN KEY(carrier_service_id, organization_id)
        REFERENCES carrier_services (id, organization_id) ON DELETE CASCADE,
{_OWN}
);
CREATE INDEX ix_rate_cards_route
    ON rate_cards (organization_id, origin_country, destination_country);
CREATE TABLE shipment_prices (
    shipment_id UUID NOT NULL,
    rate_card_id UUID NOT NULL,
    priced_on DATE NOT NULL,
    basis JSONB NOT NULL,
    lines JSONB NOT NULL,
    total NUMERIC(14, 2) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    reason VARCHAR(10) NOT NULL,
    superseded BOOLEAN DEFAULT false NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
    created_by UUID,
    FOREIGN KEY(created_by) REFERENCES users (id),
    FOREIGN KEY(shipment_id, organization_id)
        REFERENCES shipments (id, organization_id) ON DELETE CASCADE,
    -- No cascade: a card that has priced something stays.
    FOREIGN KEY(rate_card_id, organization_id) REFERENCES rate_cards (id, organization_id),
{_OWN}
);
CREATE INDEX ix_shipment_prices_shipment_id ON shipment_prices (shipment_id);
CREATE INDEX ix_shipment_prices_rate_card_id ON shipment_prices (rate_card_id);
"""

NAMES = ("rate_cards", "shipment_prices")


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


def downgrade() -> None:
    for table in reversed(NAMES):
        op.execute(f"DROP TABLE IF EXISTS {table}")
    op.execute("ALTER TABLE carrier_services DROP COLUMN is_active")
