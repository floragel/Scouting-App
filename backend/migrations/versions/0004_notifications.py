"""Notifications: user preferences, Web Push subscriptions, sent log.

Revision ID: 0004_notify
Revises: 0003_live
"""
import sqlalchemy as sa
from alembic import op

revision = '0004_notify'
down_revision = '0003_live'
branch_labels = None
depends_on = None


def upgrade():
    insp = sa.inspect(op.get_bind())
    if 'notify_prefs' not in {c['name'] for c in insp.get_columns('user')}:
        with op.batch_alter_table('user') as b:
            b.add_column(sa.Column('notify_prefs', sa.Text(), nullable=True))
    if not insp.has_table('push_subscription'):
        op.create_table(
            'push_subscription',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True),
            sa.Column('endpoint', sa.Text(), nullable=False, unique=True),
            sa.Column('p256dh', sa.String(255), nullable=False),
            sa.Column('auth', sa.String(255), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
        )
    if not insp.has_table('notification_log'):
        op.create_table(
            'notification_log',
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id', ondelete='CASCADE'), primary_key=True),
            sa.Column('key', sa.String(120), primary_key=True),
            sa.Column('sent_at', sa.DateTime(), nullable=False, index=True),
        )


def downgrade():
    op.drop_table('notification_log')
    op.drop_table('push_subscription')
    with op.batch_alter_table('user') as b:
        b.drop_column('notify_prefs')
