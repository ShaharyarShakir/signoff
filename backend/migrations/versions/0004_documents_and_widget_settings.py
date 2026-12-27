"""documents and widget settings"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

# A site key is public: it stands in the HTML of the shop's site. So the demo shops can
# have fixed ones here, and nobody has to set them up.
DEMO_SETTINGS = (
    ("kettle-and-co", "pk_6b1f0c5e9a7d4c2f8e3a1d5b7c9f2e40", "https://signoff-demo.netlify.app"),
    ("fern-and-field", "pk_d27a4e8130bf4c69a5e17c3f0b92d86a", None),
)

# A widget sends its site key before the shop is known, so row-level security cannot help.
# As with the logins of 0003, the app gets a function that answers this one question.
SHOP_OF_SITE_KEY = """
    CREATE FUNCTION shop_of_site_key(p_site_key text) RETURNS text
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
    AS $$ SELECT w.shop_id FROM public.widget_settings w WHERE w.site_key = p_site_key $$
"""

# The app may only read chunks. So the database deletes them, together with their
# document. A chunk names it as upload_id, because LlamaIndex overwrites document_id with
# a value of its own. It creates its table after this migration, so it may be missing.
DELETE_DOCUMENT_CHUNKS = """
    CREATE FUNCTION delete_document_chunks() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp
    AS $$ BEGIN
        IF to_regclass('public.data_chunks') IS NOT NULL THEN
            DELETE FROM public.data_chunks
            WHERE metadata_->>'upload_id' = OLD.id::text
            AND metadata_->>'shop_id' = OLD.shop_id;
        END IF;
        RETURN NULL;
    END $$
"""


def upgrade() -> None:
    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("shop_id", sa.Text(), nullable=False),
        sa.Column("file_name", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("status", sa.Text(), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_documents")),
        sa.ForeignKeyConstraint(["shop_id"], ["shops.id"], name=op.f("fk_documents_shop_id")),
        sa.CheckConstraint(
            "status IN ('pending', 'ready', 'failed')", name=op.f("ck_documents_status")
        ),
        sa.CheckConstraint(
            "size_bytes = octet_length(content) AND size_bytes BETWEEN 1 AND 5242880",
            name=op.f("ck_documents_size"),
        ),
        sa.CheckConstraint(
            r"length(file_name) <= 255 AND file_name ~* '\.(pdf|docx|md)$'",
            name=op.f("ck_documents_file_name"),
        ),
    )
    settings = op.create_table(
        "widget_settings",
        sa.Column("shop_id", sa.Text(), nullable=False),
        sa.Column("site_key", sa.Text(), nullable=False),
        sa.Column(
            "allowed_domains",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("customer_token_secret", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("shop_id", name=op.f("pk_widget_settings")),
        sa.ForeignKeyConstraint(
            ["shop_id"], ["shops.id"], name=op.f("fk_widget_settings_shop_id")
        ),
        sa.CheckConstraint(
            "site_key ~ '^pk_[0-9a-f]{32}$'", name=op.f("ck_widget_settings_site_key")
        ),
        sa.CheckConstraint(
            "cardinality(allowed_domains) <= 20"
            " AND array_position(allowed_domains, NULL) IS NULL",
            name=op.f("ck_widget_settings_domains"),
        ),
        sa.CheckConstraint(
            "starts_with(customer_token_secret, 'gAAAA')",
            name=op.f("ck_widget_settings_secret_encrypted"),
        ),
    )
    op.create_index(
        "uq_widget_settings_site_key", "widget_settings", ["site_key"], unique=True
    )
    op.bulk_insert(
        settings,
        [
            {"shop_id": shop, "site_key": key, "allowed_domains": [domain] if domain else []}
            for shop, key, domain in DEMO_SETTINGS
        ],
    )

    for table in ("documents", "widget_settings"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY one_shop ON {table}"
            " USING (shop_id = current_setting('app.shop_id', true))"
        )
    # Only the worker, as admin, reads the content and changes the status.
    op.execute(
        "GRANT SELECT (id, shop_id, file_name, size_bytes, status, uploaded_at),"
        " INSERT (id, shop_id, file_name, size_bytes, content), DELETE"
        " ON documents TO signoff_app"
    )
    op.execute(
        "GRANT SELECT, UPDATE (site_key, allowed_domains, customer_token_secret)"
        " ON widget_settings TO signoff_app"
    )

    op.execute(SHOP_OF_SITE_KEY)
    op.execute(DELETE_DOCUMENT_CHUNKS)
    # Everyone may run a new function, unless this is taken away.
    op.execute("REVOKE ALL ON FUNCTION shop_of_site_key(text) FROM PUBLIC")
    op.execute("REVOKE ALL ON FUNCTION delete_document_chunks() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION shop_of_site_key(text) TO signoff_app")
    op.execute(
        "CREATE TRIGGER delete_chunks AFTER DELETE ON documents"
        " FOR EACH ROW EXECUTE FUNCTION delete_document_chunks()"
    )


def downgrade() -> None:
    """Deletes all uploaded documents with their chunks, and the widget settings."""
    op.execute("DELETE FROM documents")  # the trigger deletes the chunks
    op.drop_table("documents")
    op.drop_table("widget_settings")
    op.execute("DROP FUNCTION delete_document_chunks()")
    op.execute("DROP FUNCTION shop_of_site_key(text)")
