"""Baseline: the schema as it existed before v3 (idempotent).

Creates only the tables that are missing, so it is safe to run on an
existing production database as well as on an empty one.

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-16
"""
import sqlalchemy as sa
from alembic import op

revision = '0001_baseline'
down_revision = None
branch_labels = None
depends_on = None


def _tables():
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade():
    existing = _tables()

    if 'team' not in existing:
        op.create_table(
            'team',
            sa.Column('id', sa.Integer, primary_key=True),
            sa.Column('tba_key', sa.String(50), unique=True),
            sa.Column('team_number', sa.Integer, nullable=False, unique=True),
            sa.Column('team_name', sa.Text, nullable=False),
            sa.Column('nickname', sa.Text),
            sa.Column('access_code', sa.String(50)),
        )
    if 'event' not in existing:
        op.create_table(
            'event',
            sa.Column('id', sa.Integer, primary_key=True),
            sa.Column('tba_key', sa.String(50), unique=True),
            sa.Column('name', sa.Text, nullable=False),
            sa.Column('location', sa.Text),
            sa.Column('date', sa.String(100)),
            sa.Column('status', sa.String(50)),
        )
    if 'event_team' not in existing:
        op.create_table(
            'event_team',
            sa.Column('event_id', sa.Integer, sa.ForeignKey('event.id'), primary_key=True),
            sa.Column('team_id', sa.Integer, sa.ForeignKey('team.id'), primary_key=True),
        )
    if 'user' not in existing:
        op.create_table(
            'user',
            sa.Column('id', sa.Integer, primary_key=True),
            sa.Column('email', sa.String(120), nullable=False, unique=True),
            sa.Column('password_hash', sa.String(256), nullable=False),
            sa.Column('name', sa.String(100), nullable=False),
            sa.Column('profile_picture', sa.String(255)),
            sa.Column('role', sa.String(256)),
            sa.Column('status', sa.String(50)),
            sa.Column('team_id', sa.Integer, sa.ForeignKey('team.id')),
            sa.Column('last_login', sa.DateTime),
            sa.Column('last_active', sa.DateTime),
            sa.Column('reset_token', sa.String(100), unique=True),
            sa.Column('reset_token_expiry', sa.DateTime),
            sa.Column('password_plain', sa.String(256)),
            sa.Column('join_date', sa.String(20)),
            sa.Column('matches_scouted', sa.Integer),
            sa.Column('partner_id', sa.Integer, sa.ForeignKey('user.id')),
        )
    if 'pit_scout_data' not in existing:
        op.create_table(
            'pit_scout_data',
            sa.Column('id', sa.Integer, primary_key=True),
            sa.Column('team_id', sa.Integer, sa.ForeignKey('team.id'), nullable=False),
            sa.Column('event_id', sa.Integer, sa.ForeignKey('event.id'), nullable=False),
            sa.Column('drivetrain_type', sa.String(50)),
            sa.Column('weight', sa.Float),
            sa.Column('motor_type', sa.String(100)),
            sa.Column('motor_count', sa.Integer),
            sa.Column('dimensions_l', sa.Float),
            sa.Column('dimensions_w', sa.Float),
            sa.Column('auto_leave', sa.Boolean),
            sa.Column('auto_score_fuel', sa.Boolean),
            sa.Column('auto_collect_fuel', sa.Boolean),
            sa.Column('auto_climb_l1', sa.Boolean),
            sa.Column('max_fuel_capacity', sa.Integer),
            sa.Column('climb_level', sa.String(20)),
            sa.Column('scoring_preference', sa.String(20)),
            sa.Column('intake_type', sa.String(20)),
            sa.Column('auto_pickup', sa.Boolean),
            sa.Column('auto_coral', sa.Boolean),
            sa.Column('auto_algae', sa.Boolean),
            sa.Column('fits_under_trench', sa.Boolean),
            sa.Column('target_tower_level', sa.String(50)),
            sa.Column('fuel_capacity', sa.Integer),
            sa.Column('notes', sa.Text),
            sa.Column('photo_path', sa.String(255)),
            sa.Column('scouter_id', sa.Integer, sa.ForeignKey('user.id')),
            sa.UniqueConstraint('team_id', 'event_id', name='_team_event_pit_uc'),
        )
    if 'match_scout_data' not in existing:
        op.create_table(
            'match_scout_data',
            sa.Column('id', sa.Integer, primary_key=True),
            sa.Column('team_id', sa.Integer, sa.ForeignKey('team.id'), nullable=False),
            sa.Column('event_id', sa.Integer, sa.ForeignKey('event.id'), nullable=False),
            sa.Column('match_number', sa.Integer, nullable=False),
            sa.Column('starting_position', sa.String(255)),
            sa.Column('auto_trajectory', sa.Text),
            sa.Column('auto_start_balls', sa.Integer),
            sa.Column('auto_balls_shot', sa.Integer),
            sa.Column('auto_balls_scored', sa.Integer),
            sa.Column('auto_climb', sa.String(50)),
            sa.Column('teleop_intake_speed', sa.Integer),
            sa.Column('teleop_shooter_accuracy', sa.Integer),
            sa.Column('teleop_balls_shot', sa.Integer),
            sa.Column('passes_bump', sa.Boolean),
            sa.Column('passes_trench', sa.Boolean),
            sa.Column('endgame_climb', sa.String(50)),
            sa.Column('notes', sa.Text),
            sa.Column('strategy_image_url', sa.String(255)),
            sa.Column('scouter_id', sa.Integer, sa.ForeignKey('user.id')),
            sa.UniqueConstraint('team_id', 'event_id', 'match_number', name='_team_event_match_uc'),
        )
    if 'scout_assignment' not in existing:
        op.create_table(
            'scout_assignment',
            sa.Column('id', sa.Integer, primary_key=True),
            sa.Column('user_id', sa.Integer, sa.ForeignKey('user.id'), nullable=False),
            sa.Column('assignment_type', sa.String(20)),
            sa.Column('match_key', sa.String(50), nullable=False),
            sa.Column('team_key', sa.String(50), nullable=False),
            sa.Column('alliance_color', sa.String(20)),
            sa.Column('status', sa.String(50)),
        )


def downgrade():
    pass  # never drop the baseline
