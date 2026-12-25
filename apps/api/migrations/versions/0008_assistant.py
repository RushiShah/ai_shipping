"""AI Command Center: conversations, messages, tool runs, permission"""

from alembic import op

revision = "0008"
down_revision = "0007"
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
CREATE TABLE ai_conversations (
    user_id UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    title VARCHAR(120) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
{_OWN}
);
CREATE INDEX ix_ai_conversations_owner
    ON ai_conversations (organization_id, user_id, updated_at);
CREATE TABLE ai_messages (
    conversation_id UUID NOT NULL,
    role VARCHAR(10) NOT NULL,
    text VARCHAR(1000) NOT NULL,
    answer JSONB,
    projects JSONB,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
    FOREIGN KEY(conversation_id, organization_id)
        REFERENCES ai_conversations (id, organization_id) ON DELETE CASCADE,
{_OWN}
);
CREATE INDEX ix_ai_messages_conversation ON ai_messages (conversation_id, created_at);
CREATE TABLE ai_tool_runs (
    message_id UUID NOT NULL,
    position INTEGER NOT NULL,
    agent VARCHAR(40) NOT NULL,
    tool VARCHAR(40) NOT NULL,
    args JSONB NOT NULL,
    status VARCHAR(10) NOT NULL,
    duration_ms INTEGER NOT NULL,
    error VARCHAR(300),
    FOREIGN KEY(message_id, organization_id)
        REFERENCES ai_messages (id, organization_id) ON DELETE CASCADE,
{_OWN}
);
CREATE INDEX ix_ai_tool_runs_message ON ai_tool_runs (message_id);
"""

NAMES = ("ai_tool_runs", "ai_messages", "ai_conversations")
PERMISSION = "assistant:use"
TEMPLATES = ("org_admin", "ops_manager", "operator", "finance", "compliance", "viewer")


def _unforced(statements: list[str]) -> None:
    """Change every organization's roles: the owner is otherwise bound by row-level security."""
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
    templates = ", ".join(f"'{t}'" for t in TEMPLATES)
    _unforced(
        [
            "INSERT INTO role_permissions (role_id, organization_id, permission) "
            f"SELECT id, organization_id, '{PERMISSION}' FROM roles "
            f"WHERE template_key IN ({templates})"
        ]
    )


def downgrade() -> None:
    _unforced([f"DELETE FROM role_permissions WHERE permission = '{PERMISSION}'"])
    for table in NAMES:
        op.execute(f"DROP TABLE IF EXISTS {table}")
