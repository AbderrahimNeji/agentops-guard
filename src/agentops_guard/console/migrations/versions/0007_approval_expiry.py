"""approvals expire, expired incidents are re-evaluated, unverified failures become unknown

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-26 18:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('actionrecord', schema=None) as batch_op:
        batch_op.add_column(sa.Column('expires_at', sa.Float(), nullable=True))
    with op.batch_alter_table('incident', schema=None) as batch_op:
        batch_op.add_column(sa.Column('reevaluation_of', sa.String(), nullable=True))
        batch_op.add_column(sa.Column('reevaluated_as', sa.String(), nullable=True))
    # Requests already waiting get the default one-hour limit, counted from when they were raised
    op.execute("UPDATE actionrecord SET expires_at = created_at + 3600 WHERE status = 'pending'")
    # Until now "failed" meant "raised an error", without checking the target
    op.execute("UPDATE incident SET status = 'needs_check' WHERE status = 'failed' AND id IN "
               "(SELECT incident_id FROM actionrecord WHERE status = 'failed')")
    op.execute("UPDATE actionrecord SET status = 'unknown' WHERE status = 'failed'")


def downgrade() -> None:
    op.execute("UPDATE actionrecord SET status = 'failed' WHERE status IN ('unknown', 'running')")
    op.execute("UPDATE actionrecord SET status = 'rejected' WHERE status = 'expired'")
    op.execute("UPDATE incident SET status = 'failed' WHERE status = 'needs_check'")
    op.execute("UPDATE incident SET status = 'contained' WHERE status = 'expired'")
    with op.batch_alter_table('incident', schema=None) as batch_op:
        batch_op.drop_column('reevaluated_as')
        batch_op.drop_column('reevaluation_of')
    with op.batch_alter_table('actionrecord', schema=None) as batch_op:
        batch_op.drop_column('expires_at')
