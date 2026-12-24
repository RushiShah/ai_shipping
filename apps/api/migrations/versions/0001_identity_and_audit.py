"""identity and audit tables with row-level security"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TABLES = """
CREATE TABLE users (
    id uuid PRIMARY KEY,
    email varchar(320) NOT NULL UNIQUE CHECK (email = lower(email)),
    full_name varchar(200) NOT NULL,
    password_hash varchar NOT NULL,
    must_change_password boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE organizations (
    id uuid PRIMARY KEY,
    name varchar(200) NOT NULL,
    settings jsonb NOT NULL DEFAULT '{}',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE sessions (
    id uuid PRIMARY KEY,
    token_hash varchar(64) NOT NULL UNIQUE,
    csrf_token varchar(64) NOT NULL,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    organization_id uuid REFERENCES organizations(id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    last_seen_at timestamptz NOT NULL,
    revoked_at timestamptz
);
CREATE INDEX ix_sessions_user_id ON sessions (user_id);
CREATE TABLE login_attempts (
    id uuid PRIMARY KEY,
    email varchar(320) NOT NULL,
    at timestamptz NOT NULL DEFAULT now(),
    succeeded boolean NOT NULL
);
CREATE INDEX ix_login_attempts_email_at ON login_attempts (email, at);
CREATE TABLE roles (
    id uuid PRIMARY KEY,
    organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    name varchar(100) NOT NULL,
    template_key varchar(50),
    CONSTRAINT uq_roles_org_name UNIQUE (organization_id, name),
    CONSTRAINT uq_roles_id_org UNIQUE (id, organization_id)
);
CREATE TABLE role_permissions (
    role_id uuid NOT NULL,
    permission varchar(100) NOT NULL,
    organization_id uuid NOT NULL,
    PRIMARY KEY (role_id, permission),
    FOREIGN KEY (role_id, organization_id) REFERENCES roles(id, organization_id) ON DELETE CASCADE
);
CREATE TABLE projects (
    id uuid PRIMARY KEY,
    organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    name varchar(200) NOT NULL,
    is_active boolean NOT NULL DEFAULT true,
    CONSTRAINT uq_projects_org_name UNIQUE (organization_id, name),
    CONSTRAINT uq_projects_id_org UNIQUE (id, organization_id)
);
CREATE TABLE memberships (
    id uuid PRIMARY KEY,
    organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role_id uuid NOT NULL,
    is_active boolean NOT NULL DEFAULT true,
    all_projects boolean NOT NULL DEFAULT true,
    CONSTRAINT uq_memberships_org_user UNIQUE (organization_id, user_id),
    CONSTRAINT uq_memberships_id_org UNIQUE (id, organization_id),
    FOREIGN KEY (role_id, organization_id) REFERENCES roles(id, organization_id)
);
CREATE INDEX ix_memberships_user_id ON memberships (user_id);
CREATE TABLE membership_projects (
    membership_id uuid NOT NULL,
    project_id uuid NOT NULL,
    organization_id uuid NOT NULL,
    PRIMARY KEY (membership_id, project_id),
    FOREIGN KEY (membership_id, organization_id)
        REFERENCES memberships(id, organization_id) ON DELETE CASCADE,
    FOREIGN KEY (project_id, organization_id)
        REFERENCES projects(id, organization_id) ON DELETE CASCADE
);
CREATE TABLE audit_logs (
    id uuid PRIMARY KEY,
    organization_id uuid NOT NULL REFERENCES organizations(id),
    actor_user_id uuid REFERENCES users(id),
    action varchar(50) NOT NULL,
    entity_type varchar(50) NOT NULL,
    entity_id uuid,
    before jsonb,
    after jsonb,
    correlation_id varchar(64) NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_audit_logs_org_created ON audit_logs (organization_id, created_at);
"""

TENANT_TABLES = (
    "roles",
    "role_permissions",
    "projects",
    "memberships",
    "membership_projects",
    "audit_logs",
)
ALL_TABLES = ("users", "organizations", "sessions", "login_attempts", *TENANT_TABLES)


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION app_current_org() RETURNS uuid LANGUAGE sql STABLE AS
            $$ SELECT nullif(current_setting('app.current_org', true), '')::uuid $$;
        CREATE FUNCTION app_current_user() RETURNS uuid LANGUAGE sql STABLE AS
            $$ SELECT nullif(current_setting('app.current_user', true), '')::uuid $$;
        """
    )
    op.execute(TABLES)
    for table in ("organizations", *TENANT_TABLES):
        column = "id" if table == "organizations" else "organization_id"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING ({column} = app_current_org()) WITH CHECK ({column} = app_current_org())"
        )
    # Before an organization is chosen, a user may list their own memberships. Never otherwise.
    op.execute(
        """
        CREATE POLICY own_memberships ON memberships FOR SELECT
            USING (app_current_org() IS NULL AND user_id = app_current_user());
        CREATE POLICY own_organizations ON organizations FOR SELECT
            USING (app_current_org() IS NULL AND EXISTS (
                SELECT 1 FROM memberships m
                WHERE m.organization_id = organizations.id AND m.user_id = app_current_user()));
        """
    )
    for table in ALL_TABLES:
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO logistics_app")
    op.execute("REVOKE UPDATE, DELETE ON audit_logs FROM logistics_app")


def downgrade() -> None:
    for table in reversed(ALL_TABLES):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    op.execute("DROP FUNCTION IF EXISTS app_current_org()")
    op.execute("DROP FUNCTION IF EXISTS app_current_user()")
