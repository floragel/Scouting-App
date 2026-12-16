"""v3: security fixes, per-team data isolation, indexes, caches, shared pick list.

* Removes the plain-text password column (``user.password_plain``).
* Adds ``org_team_id`` to scouting data so each team only sees its own data,
  and back-fills it from the scouter's team.
* Adds ``match_key`` / ``comp_level`` so playoff matches no longer collide with
  qualification matches of the same number.
* Adds ``event.year`` (replaces slow ``date LIKE '%2026%'`` filters).
* Adds indexes on every foreign key used for filtering.
* New tables: ``tba_cache``, ``auth_attempt``, ``pick_list``.

Every step checks the live schema first, so it also repairs databases whose
schema drifted from the models (columns added by hand, etc.).

Revision ID: 0002_v3
Revises: 0001_baseline
"""
import sqlalchemy as sa
from alembic import op

revision = '0002_v3'
down_revision = '0001_baseline'
branch_labels = None
depends_on = None


def _insp():
    return sa.inspect(op.get_bind())


def _cols(table):
    return {c['name'] for c in _insp().get_columns(table)}


def _uniques(table):
    return {u['name'] for u in _insp().get_unique_constraints(table) if u.get('name')}


def _indexes(table):
    return {i['name'] for i in _insp().get_indexes(table)}


def _add(table, *columns):
    have = _cols(table)
    missing = [c for c in columns if c.name not in have]
    if missing:
        with op.batch_alter_table(table) as b:
            for c in missing:
                b.add_column(c)


def _index(table, name, cols, unique=False):
    if name not in _indexes(table):
        op.create_index(name, table, cols, unique=unique)


def upgrade():
    bind = op.get_bind()
    tables = set(_insp().get_table_names())

    # ── team ──
    _add('team',
         sa.Column('access_code', sa.String(50)),
         sa.Column('city', sa.String(120)),
         sa.Column('state_prov', sa.String(120)),
         sa.Column('country', sa.String(120)),
         sa.Column('active_event_key', sa.String(50)))
    bind.execute(sa.text("UPDATE team SET tba_key = 'frc' || CAST(team_number AS VARCHAR) WHERE tba_key IS NULL"))

    # ── event ──
    _add('event', sa.Column('end_date', sa.String(20)), sa.Column('year', sa.Integer))
    rows = bind.execute(sa.text('SELECT id, tba_key, date FROM event WHERE year IS NULL')).fetchall()
    for eid, key, date in rows:
        year = None
        for src in (key, date):
            if src and str(src)[:4].isdigit():
                year = int(str(src)[:4])
                break
        if year is None and date:
            digits = [p for p in str(date).replace('/', '-').split('-') if len(p) == 4 and p.isdigit()]
            year = int(digits[0]) if digits else None
        if year:
            bind.execute(sa.text('UPDATE event SET year = :y WHERE id = :i'), {'y': year, 'i': eid})
    _index('event', 'ix_event_year', ['year'])

    # ── user ──
    _add('user',
         sa.Column('profile_picture', sa.String(255)),
         sa.Column('last_login', sa.DateTime),
         sa.Column('last_active', sa.DateTime),
         sa.Column('reset_token', sa.String(100)),
         sa.Column('reset_token_expiry', sa.DateTime),
         sa.Column('join_date', sa.String(20)),
         sa.Column('matches_scouted', sa.Integer),
         sa.Column('partner_id', sa.Integer),
         sa.Column('session_version', sa.Integer, nullable=False, server_default='0'))
    # Plain-text passwords must never be stored: drop the column.
    if 'password_plain' in _cols('user'):
        with op.batch_alter_table('user') as b:
            b.drop_column('password_plain')
    # Old reset tokens were stored in clear text: invalidate them.
    bind.execute(sa.text('UPDATE "user" SET reset_token = NULL, reset_token_expiry = NULL'))
    bind.execute(sa.text("UPDATE \"user\" SET email = LOWER(TRIM(email))"))
    _index('user', 'ix_user_team_id', ['team_id'])
    _index('user', 'ix_user_last_active', ['last_active'])

    # Organisation used to back-fill data whose scouter is unknown:
    # the team with the most members (the original single-team deployment).
    fallback_org = bind.execute(sa.text(
        'SELECT team_id FROM "user" WHERE team_id IS NOT NULL GROUP BY team_id ORDER BY COUNT(*) DESC LIMIT 1'
    )).scalar()

    # ── pit_scout_data ──
    _add('pit_scout_data',
         sa.Column('org_team_id', sa.Integer),
         sa.Column('scouter_id', sa.Integer),
         sa.Column('photo_path', sa.String(255)),
         sa.Column('max_fuel_capacity', sa.Integer),
         sa.Column('climb_level', sa.String(20)),
         sa.Column('scoring_preference', sa.String(20)),
         sa.Column('intake_type', sa.String(20)),
         sa.Column('auto_leave', sa.Boolean),
         sa.Column('auto_score_fuel', sa.Boolean),
         sa.Column('auto_collect_fuel', sa.Boolean),
         sa.Column('auto_climb_l1', sa.Boolean),
         sa.Column('auto_pickup', sa.Boolean),
         sa.Column('auto_coral', sa.Boolean),
         sa.Column('auto_algae', sa.Boolean),
         sa.Column('fits_under_trench', sa.Boolean),
         sa.Column('target_tower_level', sa.String(50)),
         sa.Column('fuel_capacity', sa.Integer),
         sa.Column('created_at', sa.DateTime),
         sa.Column('updated_at', sa.DateTime))
    bind.execute(sa.text(
        'UPDATE pit_scout_data SET org_team_id = (SELECT u.team_id FROM "user" u WHERE u.id = pit_scout_data.scouter_id) '
        'WHERE org_team_id IS NULL AND scouter_id IS NOT NULL'))
    if fallback_org:
        bind.execute(sa.text('UPDATE pit_scout_data SET org_team_id = :o WHERE org_team_id IS NULL'), {'o': fallback_org})
    with op.batch_alter_table('pit_scout_data') as b:
        if '_team_event_pit_uc' in _uniques('pit_scout_data'):
            b.drop_constraint('_team_event_pit_uc', type_='unique')
    if 'uq_pit_org_team_event' not in _uniques('pit_scout_data'):
        with op.batch_alter_table('pit_scout_data') as b:
            b.create_unique_constraint('uq_pit_org_team_event', ['org_team_id', 'team_id', 'event_id'])
    for name, cols in [('ix_pit_scout_data_org_team_id', ['org_team_id']),
                       ('ix_pit_scout_data_team_id', ['team_id']),
                       ('ix_pit_scout_data_event_id', ['event_id']),
                       ('ix_pit_scout_data_scouter_id', ['scouter_id'])]:
        _index('pit_scout_data', name, cols)

    # ── match_scout_data ──
    _add('match_scout_data',
         sa.Column('org_team_id', sa.Integer),
         sa.Column('match_key', sa.String(50)),
         sa.Column('comp_level', sa.String(4)),
         sa.Column('scouter_id', sa.Integer),
         sa.Column('starting_position', sa.String(255)),
         sa.Column('auto_trajectory', sa.Text),
         sa.Column('auto_start_balls', sa.Integer),
         sa.Column('auto_balls_shot', sa.Integer),
         sa.Column('auto_climb', sa.String(50)),
         sa.Column('teleop_intake_speed', sa.Integer),
         sa.Column('passes_bump', sa.Boolean),
         sa.Column('passes_trench', sa.Boolean),
         sa.Column('strategy_image_url', sa.String(255)),
         sa.Column('created_at', sa.DateTime),
         sa.Column('updated_at', sa.DateTime))
    bind.execute(sa.text(
        'UPDATE match_scout_data SET org_team_id = (SELECT u.team_id FROM "user" u WHERE u.id = match_scout_data.scouter_id) '
        'WHERE org_team_id IS NULL AND scouter_id IS NOT NULL'))
    if fallback_org:
        bind.execute(sa.text('UPDATE match_scout_data SET org_team_id = :o WHERE org_team_id IS NULL'), {'o': fallback_org})
    bind.execute(sa.text("UPDATE match_scout_data SET comp_level = 'qm' WHERE comp_level IS NULL"))
    bind.execute(sa.text(
        "UPDATE match_scout_data SET match_key = (SELECT e.tba_key FROM event e WHERE e.id = match_scout_data.event_id) "
        "|| '_qm' || CAST(match_number AS VARCHAR) WHERE match_key IS NULL"))
    with op.batch_alter_table('match_scout_data') as b:
        if '_team_event_match_uc' in _uniques('match_scout_data'):
            b.drop_constraint('_team_event_match_uc', type_='unique')
    if 'uq_match_org_event_team_key' not in _uniques('match_scout_data'):
        with op.batch_alter_table('match_scout_data') as b:
            b.create_unique_constraint('uq_match_org_event_team_key', ['org_team_id', 'event_id', 'team_id', 'match_key'])
    for name, cols in [('ix_match_scout_data_org_team_id', ['org_team_id']),
                       ('ix_match_scout_data_team_id', ['team_id']),
                       ('ix_match_scout_data_event_id', ['event_id']),
                       ('ix_match_scout_data_scouter_id', ['scouter_id']),
                       ('ix_match_org_event', ['org_team_id', 'event_id'])]:
        _index('match_scout_data', name, cols)

    # ── scout_assignment ──
    _add('scout_assignment', sa.Column('event_key', sa.String(50)), sa.Column('created_at', sa.DateTime))
    if bind.dialect.name == 'postgresql':
        bind.execute(sa.text("UPDATE scout_assignment SET event_key = split_part(match_key, '_', 1) "
                             "WHERE event_key IS NULL AND match_key LIKE '%\\_%'"))
    else:
        bind.execute(sa.text("UPDATE scout_assignment SET event_key = substr(match_key, 1, instr(match_key, '_') - 1) "
                             "WHERE event_key IS NULL AND instr(match_key, '_') > 0"))
    _index('scout_assignment', 'ix_scout_assignment_user_id', ['user_id'])
    _index('scout_assignment', 'ix_scout_assignment_event_key', ['event_key'])
    _index('scout_assignment', 'ix_assignment_user_status', ['user_id', 'status'])
    _index('scout_assignment', 'ix_assignment_match_team', ['match_key', 'team_key'])

    # ── new tables ──
    if 'tba_cache' not in tables:
        op.create_table('tba_cache',
                        sa.Column('path', sa.String(255), primary_key=True),
                        sa.Column('payload', sa.Text, nullable=False),
                        sa.Column('last_modified', sa.String(64)),
                        sa.Column('fetched_at', sa.DateTime, nullable=False))
    if 'auth_attempt' not in tables:
        op.create_table('auth_attempt',
                        sa.Column('id', sa.Integer, primary_key=True),
                        sa.Column('bucket', sa.String(160), nullable=False),
                        sa.Column('created_at', sa.DateTime, nullable=False))
        op.create_index('ix_auth_attempt_bucket', 'auth_attempt', ['bucket'])
        op.create_index('ix_auth_attempt_created_at', 'auth_attempt', ['created_at'])
    if 'pick_list' not in tables:
        op.create_table('pick_list',
                        sa.Column('id', sa.Integer, primary_key=True),
                        sa.Column('org_team_id', sa.Integer, sa.ForeignKey('team.id'), nullable=False),
                        sa.Column('event_id', sa.Integer, sa.ForeignKey('event.id')),
                        sa.Column('year', sa.Integer, nullable=False),
                        sa.Column('order_json', sa.Text, nullable=False, server_default='[]'),
                        sa.Column('notes_json', sa.Text, nullable=False, server_default='{}'),
                        sa.Column('dnp_json', sa.Text, nullable=False, server_default='[]'),
                        sa.Column('picked_json', sa.Text, nullable=False, server_default='[]'),
                        sa.Column('updated_by', sa.Integer, sa.ForeignKey('user.id', ondelete='SET NULL')),
                        sa.Column('updated_at', sa.DateTime),
                        sa.UniqueConstraint('org_team_id', 'year', name='uq_picklist_org_year'))


def downgrade():
    raise RuntimeError('Downgrading v3 is not supported (it would re-introduce security issues).')
