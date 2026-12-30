"""Enforce database row boundaries for authenticated API transactions."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

ROLE = "fieldwork_request"
TENANT = "current_setting('fieldwork.tenant', true)"
SUBJECT = "current_setting('fieldwork.subject', true)"
MEMBER_ROLE = "current_setting('fieldwork.role', true)"
MEMBER = (
    f"EXISTS (SELECT 1 FROM public.memberships WHERE tenant = {TENANT} "
    f"AND subject = {SUBJECT} AND role = {MEMBER_ROLE})"
)
SCOPE = f"tenant = {TENANT} AND {MEMBER}"
ADMIN = f"{MEMBER_ROLE} = 'admin'"
TENANT_ADMIN = f"{SCOPE} AND {ADMIN}"
OWNER = f"{SCOPE} AND subject = {SUBJECT}"
TABLES = (
    "memberships",
    "workspaces",
    "documents",
    "equipment",
    "maintenance",
    "pages",
    "chunks",
    "conversations",
    "messages",
    "feedback",
    "audit",
)


def policy(table: str, action: str, condition: str) -> None:
    using = f"USING ({condition})" if action != "INSERT" else ""
    check = f"WITH CHECK ({condition})" if action in {"ALL", "INSERT"} else ""
    op.execute(f"CREATE POLICY fieldwork_{action.lower()} ON {table} FOR {action} TO {ROLE} {using} {check}")


def upgrade() -> None:
    op.execute(f"""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE}') THEN
                CREATE ROLE {ROLE} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE}' AND (rolcanlogin OR rolsuper OR rolbypassrls)) THEN
                RAISE EXCEPTION 'Fieldwork request role must not have elevated privileges';
            END IF;
            EXECUTE format('GRANT {ROLE} TO %I', current_user);
        END $$
    """)
    op.execute(f"GRANT USAGE ON SCHEMA public TO {ROLE}")
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"GRANT SELECT ON {table} TO {ROLE}")
    policy("memberships", "SELECT", f"tenant = {TENANT} AND subject = {SUBJECT}")
    policy("workspaces", "SELECT", f"id = {TENANT} AND {MEMBER}")
    policy("documents", "SELECT", f"{SCOPE} AND (visibility = 'workspace' OR {ADMIN})")
    for table in ("documents", "equipment", "maintenance"):
        op.execute(f"GRANT INSERT, UPDATE, DELETE ON {table} TO {ROLE}")
        policy(table, "ALL", TENANT_ADMIN)
        if table != "documents":
            policy(table, "SELECT", SCOPE)
    for table in ("pages", "chunks"):
        policy(table, "SELECT", f"EXISTS (SELECT 1 FROM public.documents WHERE id = {table}.document_id)")
    for table, condition in (
        ("conversations", OWNER),
        ("messages", "EXISTS (SELECT 1 FROM public.conversations WHERE id = messages.conversation_id)"),
        ("feedback", f"{OWNER} AND EXISTS (SELECT 1 FROM public.messages WHERE id = feedback.message_id)"),
    ):
        op.execute(f"GRANT INSERT, UPDATE, DELETE ON {table} TO {ROLE}")
        policy(table, "ALL", condition)
    op.execute(f"GRANT INSERT ON audit TO {ROLE}")
    policy("audit", "INSERT", OWNER)
    # SQLAlchemy reads values returned by audit inserts for all members.
    policy("audit", "SELECT", f"{SCOPE} AND (subject = {SUBJECT} OR {ADMIN})")
    op.execute(f"""
        CREATE FUNCTION public.fieldwork_workspace_assistant_counts()
        RETURNS TABLE(conversations bigint, feedback bigint)
        LANGUAGE sql SECURITY DEFINER STABLE SET search_path = pg_catalog AS $$
            SELECT (SELECT count(*) FROM public.conversations WHERE tenant = {TENANT}),
                   (SELECT count(*) FROM public.feedback WHERE tenant = {TENANT})
            WHERE {ADMIN} AND {MEMBER}
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.fieldwork_workspace_assistant_counts() FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION public.fieldwork_workspace_assistant_counts() TO {ROLE}")


def downgrade() -> None:
    op.execute("DROP FUNCTION public.fieldwork_workspace_assistant_counts()")
    for table in TABLES:
        for action in ("select", "all", "insert"):
            op.execute(f"DROP POLICY IF EXISTS fieldwork_{action} ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON {table} FROM {ROLE}")
