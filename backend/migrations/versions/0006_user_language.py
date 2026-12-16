"""User interface language (en / fr).

Revision ID: 0006_lang
Revises: 0005_forms
"""
import sqlalchemy as sa
from alembic import op

revision = '0006_lang'
down_revision = '0005_forms'
branch_labels = None
depends_on = None


def upgrade():
    if 'language' not in {c['name'] for c in sa.inspect(op.get_bind()).get_columns('user')}:
        with op.batch_alter_table('user') as b:
            b.add_column(sa.Column('language', sa.String(5), nullable=True))


def downgrade():
    with op.batch_alter_table('user') as b:
        b.drop_column('language')
