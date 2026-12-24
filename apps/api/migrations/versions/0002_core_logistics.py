"""carriers, shipments and tracking events with row-level security"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TABLES = """
CREATE TABLE carriers (
    name VARCHAR(200) NOT NULL,
    code VARCHAR(20) NOT NULL,
    modes VARCHAR(20)[] NOT NULL,
    service_regions VARCHAR(500) NOT NULL,
    contact_name VARCHAR(200) NOT NULL,
    contact_email VARCHAR(320) NOT NULL,
    is_active BOOLEAN DEFAULT 'true' NOT NULL,
    data_origin VARCHAR(10) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    id UUID NOT NULL,
    organization_id UUID NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (id, organization_id),
    FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);
CREATE TABLE carrier_services (
    carrier_id UUID NOT NULL,
    name VARCHAR(100) NOT NULL,
    mode VARCHAR(20) NOT NULL,
    service_level VARCHAR(50) NOT NULL,
    transit_days INTEGER NOT NULL,
    id UUID NOT NULL,
    organization_id UUID NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (id, organization_id),
    UNIQUE (carrier_id, name),
    FOREIGN KEY(carrier_id, organization_id) REFERENCES carriers (id, organization_id) ON DELETE CASCADE,
    FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);
CREATE TABLE shipments (
    project_id UUID NOT NULL,
    reference VARCHAR(64) NOT NULL,
    tracking_number VARCHAR(64) NOT NULL,
    mode VARCHAR(20) NOT NULL,
    service_level VARCHAR(50) NOT NULL,
    status VARCHAR(30) NOT NULL,
    carrier_id UUID,
    carrier_service_id UUID,
    origin_city VARCHAR(100) NOT NULL,
    origin_country VARCHAR(2) NOT NULL,
    destination_city VARCHAR(100) NOT NULL,
    destination_country VARCHAR(2) NOT NULL,
    planned_pickup DATE,
    estimated_delivery DATE,
    estimate_at_pickup DATE,
    actual_delivery DATE,
    declared_value NUMERIC(14, 2),
    declared_currency VARCHAR(3),
    data_origin VARCHAR(10) NOT NULL,
    version INTEGER DEFAULT '1' NOT NULL,
    status_event_time TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    deleted_at TIMESTAMP WITH TIME ZONE,
    id UUID NOT NULL,
    organization_id UUID NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (id, organization_id),
    UNIQUE (organization_id, reference),
    FOREIGN KEY(project_id, organization_id) REFERENCES projects (id, organization_id),
    FOREIGN KEY(carrier_id, organization_id) REFERENCES carriers (id, organization_id),
    FOREIGN KEY(carrier_service_id, organization_id) REFERENCES carrier_services (id, organization_id),
    FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);
CREATE INDEX ix_shipments_carrier_tracking ON shipments (organization_id, carrier_id, tracking_number);
CREATE INDEX ix_shipments_org_created ON shipments (organization_id, created_at);
CREATE INDEX ix_shipments_org_status ON shipments (organization_id, status);
CREATE TABLE shipment_parties (
    role VARCHAR(20) NOT NULL,
    name VARCHAR(200) NOT NULL,
    contact VARCHAR(200) NOT NULL,
    email VARCHAR(320) NOT NULL,
    phone VARCHAR(50) NOT NULL,
    shipment_id UUID NOT NULL,
    id UUID NOT NULL,
    organization_id UUID NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(shipment_id, organization_id) REFERENCES shipments (id, organization_id) ON DELETE CASCADE,
    FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);
CREATE INDEX ix_shipment_parties_shipment_id ON shipment_parties (shipment_id);
CREATE TABLE shipment_addresses (
    kind VARCHAR(20) NOT NULL,
    line1 VARCHAR(300) NOT NULL,
    city VARCHAR(100) NOT NULL,
    region VARCHAR(100) NOT NULL,
    postal_code VARCHAR(20) NOT NULL,
    country VARCHAR(2) NOT NULL,
    shipment_id UUID NOT NULL,
    id UUID NOT NULL,
    organization_id UUID NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(shipment_id, organization_id) REFERENCES shipments (id, organization_id) ON DELETE CASCADE,
    FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);
CREATE INDEX ix_shipment_addresses_shipment_id ON shipment_addresses (shipment_id);
CREATE TABLE shipment_items (
    description VARCHAR(300) NOT NULL,
    quantity INTEGER NOT NULL,
    unit_value NUMERIC(14, 2),
    currency VARCHAR(3),
    country_of_origin VARCHAR(2) NOT NULL,
    shipment_id UUID NOT NULL,
    id UUID NOT NULL,
    organization_id UUID NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(shipment_id, organization_id) REFERENCES shipments (id, organization_id) ON DELETE CASCADE,
    FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);
CREATE INDEX ix_shipment_items_shipment_id ON shipment_items (shipment_id);
CREATE TABLE shipment_packages (
    count INTEGER NOT NULL,
    weight NUMERIC(12, 3) NOT NULL,
    weight_unit VARCHAR(2) NOT NULL,
    length NUMERIC(12, 3),
    width NUMERIC(12, 3),
    height NUMERIC(12, 3),
    dimension_unit VARCHAR(2),
    shipment_id UUID NOT NULL,
    id UUID NOT NULL,
    organization_id UUID NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(shipment_id, organization_id) REFERENCES shipments (id, organization_id) ON DELETE CASCADE,
    FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);
CREATE INDEX ix_shipment_packages_shipment_id ON shipment_packages (shipment_id);
CREATE TABLE shipment_notes (
    author_id UUID,
    body VARCHAR(4000) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    shipment_id UUID NOT NULL,
    id UUID NOT NULL,
    organization_id UUID NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(shipment_id, organization_id) REFERENCES shipments (id, organization_id) ON DELETE CASCADE,
    FOREIGN KEY(author_id) REFERENCES users (id),
    FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);
CREATE INDEX ix_shipment_notes_shipment_id ON shipment_notes (shipment_id);
CREATE TABLE shipment_costs (
    kind VARCHAR(10) NOT NULL,
    amount NUMERIC(14, 2) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    shipment_id UUID NOT NULL,
    id UUID NOT NULL,
    organization_id UUID NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (shipment_id, kind, currency),
    FOREIGN KEY(shipment_id, organization_id) REFERENCES shipments (id, organization_id) ON DELETE CASCADE,
    FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);
CREATE INDEX ix_shipment_costs_shipment_id ON shipment_costs (shipment_id);
CREATE TABLE shipment_estimates (
    estimated_delivery DATE NOT NULL,
    source VARCHAR(20) NOT NULL,
    set_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    shipment_id UUID NOT NULL,
    id UUID NOT NULL,
    organization_id UUID NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(shipment_id, organization_id) REFERENCES shipments (id, organization_id) ON DELETE CASCADE,
    FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);
CREATE INDEX ix_shipment_estimates_shipment_id ON shipment_estimates (shipment_id);
CREATE TABLE shipment_status_history (
    from_status VARCHAR(30),
    to_status VARCHAR(30) NOT NULL,
    changed_at TIMESTAMP WITH TIME ZONE NOT NULL,
    changed_by UUID,
    source VARCHAR(20) NOT NULL,
    shipment_id UUID NOT NULL,
    id UUID NOT NULL,
    organization_id UUID NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(shipment_id, organization_id) REFERENCES shipments (id, organization_id) ON DELETE CASCADE,
    FOREIGN KEY(changed_by) REFERENCES users (id),
    FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);
CREATE INDEX ix_shipment_status_history_shipment_id ON shipment_status_history (shipment_id);
CREATE TABLE shipment_events (
    event_time TIMESTAMP WITH TIME ZONE NOT NULL,
    received_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    code VARCHAR(30) NOT NULL,
    description VARCHAR(500) NOT NULL,
    city VARCHAR(100) NOT NULL,
    country VARCHAR(2) NOT NULL,
    source VARCHAR(20) NOT NULL,
    external_id VARCHAR(100),
    raw JSONB,
    applied BOOLEAN DEFAULT 'false' NOT NULL,
    shipment_id UUID NOT NULL,
    id UUID NOT NULL,
    organization_id UUID NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(shipment_id, organization_id) REFERENCES shipments (id, organization_id) ON DELETE CASCADE,
    FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);
CREATE INDEX ix_shipment_events_org_time ON shipment_events (organization_id, event_time);
CREATE INDEX ix_shipment_events_shipment_id ON shipment_events (shipment_id);
CREATE UNIQUE INDEX uq_shipment_events_external ON shipment_events (organization_id, source, external_id) WHERE external_id is not null;
CREATE UNIQUE INDEX uq_carriers_org_code ON carriers (organization_id, lower(code));
"""

NAMES = (
    "carriers",
    "carrier_services",
    "shipments",
    "shipment_parties",
    "shipment_addresses",
    "shipment_items",
    "shipment_packages",
    "shipment_notes",
    "shipment_costs",
    "shipment_estimates",
    "shipment_status_history",
    "shipment_events",
)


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
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
