"""Persist the personal verdict threshold independently of analysis history."""
from alembic import op
import sqlalchemy as sa

revision = '0020'
down_revision = '0019'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('preferences', sa.Column('verdict_threshold', sa.Integer(), server_default='70', nullable=False))
    op.create_check_constraint('verdict_threshold', 'preferences',
        'verdict_threshold BETWEEN 50 AND 90 AND verdict_threshold % 5 = 0')


def downgrade():
    op.drop_constraint('verdict_threshold', 'preferences', type_='check')
    op.drop_column('preferences', 'verdict_threshold')
