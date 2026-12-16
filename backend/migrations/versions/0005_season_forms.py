"""Season-configurable scouting forms.

* New table ``season_form`` (one per team, season and kind: match / pit).
* ``extra_json`` on match and pit rows stores the answers to the custom fields.

Revision ID: 0005_forms
Revises: 0004_notify
"""
import sqlalchemy as sa
from alembic import op

revision = '0005_forms'
down_revision = '0004_notify'
branch_labels = None
depends_on = None


def upgrade():
    insp = sa.inspect(op.get_bind())
    for table in ('match_scout_data', 'pit_scout_data'):
        if 'extra_json' not in {c['name'] for c in insp.get_columns(table)}:
            with op.batch_alter_table(table) as b:
                b.add_column(sa.Column('extra_json', sa.Text(), nullable=True))
    if not insp.has_table('season_form'):
        op.create_table(
            'season_form',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('org_team_id', sa.Integer(), sa.ForeignKey('team.id'), nullable=False),
            sa.Column('year', sa.Integer(), nullable=False),
            sa.Column('kind', sa.String(10), nullable=False),
            sa.Column('config_json', sa.Text(), nullable=False, server_default='{}'),
            sa.Column('updated_by', sa.Integer(), sa.ForeignKey('user.id', ondelete='SET NULL'), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.UniqueConstraint('org_team_id', 'year', 'kind', name='uq_season_form'),
        )


def downgrade():
    op.drop_table('season_form')
    for table in ('match_scout_data', 'pit_scout_data'):
        with op.batch_alter_table(table) as b:
            b.drop_column('extra_json')
