"""Live sync: pick list version counter and presence table.

Revision ID: 0003_live
Revises: 0002_v3
"""
import sqlalchemy as sa
from alembic import op

revision = '0003_live'
down_revision = '0002_v3'
branch_labels = None
depends_on = None


def upgrade():
    insp = sa.inspect(op.get_bind())
    cols = {c['name'] for c in insp.get_columns('pick_list')}
    if 'version' not in cols:
        with op.batch_alter_table('pick_list') as b:
            b.add_column(sa.Column('version', sa.Integer(), nullable=False, server_default='0'))
    if not insp.has_table('live_presence'):
        op.create_table(
            'live_presence',
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id', ondelete='CASCADE'), primary_key=True),
            sa.Column('channel', sa.String(64), primary_key=True),
            sa.Column('seen_at', sa.DateTime(), nullable=False),
        )
        op.create_index('ix_live_presence_channel_seen', 'live_presence', ['channel', 'seen_at'])


def downgrade():
    op.drop_index('ix_live_presence_channel_seen', table_name='live_presence')
    op.drop_table('live_presence')
    with op.batch_alter_table('pick_list') as b:
        b.drop_column('version')
