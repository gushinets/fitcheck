"""Add FitCheck browser attempts and Portal-scoped identities and credentials."""

import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def scope_columns():
    return (
        sa.Column("consumer_id", sa.Text(), primary_key=True),
        sa.Column("tenant_id", sa.Text(), primary_key=True),
        sa.Column("region", sa.Text(), primary_key=True),
        sa.Column("portal_user_id", sa.Uuid(), primary_key=True),
    )


def upgrade():
    op.alter_column("users", "normalized_email", existing_type=sa.String(254), nullable=True)
    op.alter_column("users", "password_hash", existing_type=sa.String(1024), nullable=True)
    op.create_table(
        "portal_policy_floors", *scope_columns(),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("revision BETWEEN 0 AND 9007199254740991", name=op.f("ck_portal_policy_floors_revision")),
    )
    op.create_table(
        "portal_users", *scope_columns(),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True),
    )
    op.create_table(
        "portal_browsers",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("generation", sa.Uuid(), nullable=False),
        sa.Column("retain_until", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_portal_browsers_retain_until", "portal_browsers", ["retain_until"])
    op.create_table(
        "portal_attempts",
        sa.Column("state_digest", sa.String(64), primary_key=True),
        sa.Column("browser_digest", sa.String(64), sa.ForeignKey("portal_browsers.digest", ondelete="CASCADE"), nullable=False),
        sa.Column("generation", sa.Uuid(), nullable=False),
        sa.Column("verifier", sa.String(43), nullable=False),
        sa.Column("return_path", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_portal_attempts_browser_digest", "portal_attempts", ["browser_digest"])
    op.create_index("ix_portal_attempts_expires_at", "portal_attempts", ["expires_at"])
    op.create_table(
        "portal_credentials",
        sa.Column("session_id", sa.Uuid(), sa.ForeignKey("auth_sessions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("browser_digest", sa.String(64), sa.ForeignKey("portal_browsers.digest", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("generation", sa.Uuid(), nullable=False),
        sa.Column("key_id", sa.String(64), nullable=False),
        sa.Column("ciphertext", sa.LargeBinary(), nullable=False),
        sa.Column("hard_deadline", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_portal_credentials_hard_deadline", "portal_credentials", ["hard_deadline"])


def downgrade():
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM users WHERE normalized_email IS NULL OR password_hash IS NULL)
        THEN RAISE EXCEPTION 'Cannot downgrade while Portal-only FitCheck users exist';
        END IF;
    END $$""")
    for table in ("portal_credentials", "portal_attempts", "portal_browsers", "portal_users", "portal_policy_floors"):
        op.drop_table(table)
    op.alter_column("users", "password_hash", existing_type=sa.String(1024), nullable=False)
    op.alter_column("users", "normalized_email", existing_type=sa.String(254), nullable=False)
