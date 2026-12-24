"""Keep the vacancy rollback-readable and store source metadata separately."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('drafts', sa.Column('source', postgresql.JSONB(), nullable=True))
    # Repair draft envelopes written by the initial DEV-1054 implementation.
    op.execute("""UPDATE drafts SET source = CASE
        WHEN jsonb_typeof(vacancy->'rawSource')='string' THEN
            jsonb_build_object('vacancyId', vacancy#>>'{vacancy,id}', 'text', vacancy->>'rawSource')
        ELSE NULL END, vacancy = vacancy->'vacancy'
        WHERE jsonb_typeof(vacancy->'vacancy')='object'""")


def downgrade():
    op.drop_column('drafts', 'source')
