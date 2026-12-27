"""every action, automatic or approved, keeps the id the target knows it by

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-27 14:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('actionrecord', schema=None) as batch_op:
        batch_op.add_column(sa.Column('op_id', sa.String(), nullable=True))
    # The id approved actions used until now
    op.execute("UPDATE actionrecord SET op_id = incident_id || ':' || id WHERE verdict = 'needs_approval'")


def downgrade() -> None:
    with op.batch_alter_table('actionrecord', schema=None) as batch_op:
        batch_op.drop_column('op_id')
