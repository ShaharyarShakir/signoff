"""users and login sessions"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

# A login comes before the shop is known, so row-level security cannot help here. The
# app gets no rights on the two tables. It gets these functions instead, which run with
# the rights of the owner and each answer one narrow question. The fixed search_path
# stops a caller from putting its own table in the place of ours.
FUNCTIONS = {
    "find_login(p_email text)": """
        RETURNS TABLE (user_id uuid, password_hash text) LANGUAGE sql STABLE
        AS $$
            SELECT u.id, u.password_hash FROM public.users u WHERE u.email = p_email
        $$""",
    "start_session(p_user_id uuid, p_token_hash text, p_expires_at timestamptz)": """
        RETURNS void LANGUAGE sql
        AS $$
            DELETE FROM public.login_sessions WHERE expires_at <= now();
            INSERT INTO public.login_sessions (token_hash, user_id, expires_at)
            VALUES (p_token_hash, p_user_id, p_expires_at)
        $$""",
    "find_session(p_token_hash text)": """
        RETURNS TABLE (email text, role text, shop_id text) LANGUAGE sql STABLE
        AS $$
            SELECT u.email, u.role, u.shop_id
            FROM public.login_sessions s JOIN public.users u ON u.id = s.user_id
            WHERE s.token_hash = p_token_hash AND s.expires_at > now()
        $$""",
    "end_session(p_token_hash text)": """
        RETURNS void LANGUAGE sql
        AS $$ DELETE FROM public.login_sessions WHERE token_hash = p_token_hash $$""",
    # For the platform admin, who belongs to no shop.
    "all_shops()": """
        RETURNS TABLE (id text, name text) LANGUAGE sql STABLE
        AS $$ SELECT s.id, s.name FROM public.shops s ORDER BY s.id $$""",
}


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("shop_id", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.ForeignKeyConstraint(["shop_id"], ["shops.id"], name=op.f("fk_users_shop_id")),
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_users_email_lowercase")),
        sa.CheckConstraint(
            "role IN ('shop_admin', 'platform_admin')", name=op.f("ck_users_role")
        ),
        sa.CheckConstraint(
            "(role = 'shop_admin') = (shop_id IS NOT NULL)",
            name=op.f("ck_users_shop_admin_has_shop"),
        ),
    )
    op.create_index("uq_users_email", "users", ["email"], unique=True)
    op.create_table(
        "login_sessions",
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("token_hash", name=op.f("pk_login_sessions")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_login_sessions_user_id"),
            ondelete="CASCADE",
        ),
    )
    # No policy: even with a right granted by mistake, the app would see no rows.
    for table in ("users", "login_sessions"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")

    for signature, body in FUNCTIONS.items():
        op.execute(
            f"CREATE FUNCTION {signature} {body}"
            " SECURITY DEFINER SET search_path = pg_catalog, pg_temp"
        )
        # Everyone may run a new function, unless this is taken away.
        op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO signoff_app")


def downgrade() -> None:
    """Deletes all staff accounts."""
    for signature in FUNCTIONS:
        op.execute(f"DROP FUNCTION {signature}")
    op.drop_table("login_sessions")
    op.drop_table("users")
