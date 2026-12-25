"""Allow encrypted, context-bound PKCE verifiers in browser login attempts."""

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column("portal_attempts", "verifier", existing_type=sa.String(43), type_=sa.Text())


def downgrade():
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM portal_attempts WHERE length(verifier) > 43)
        THEN RAISE EXCEPTION 'Cannot downgrade while encrypted login attempts exist';
        END IF;
    END $$""")
    op.alter_column("portal_attempts", "verifier", existing_type=sa.Text(), type_=sa.String(43))
