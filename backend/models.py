"""Database models.

Notes on multi-team isolation
-----------------------------
Several FRC teams can use the same deployment. Every piece of scouting data
(match / pit) therefore belongs to the *organisation team* whose members
collected it (``org_team_id``). All reads and writes go through
``services.scope`` helpers which filter on the current user's team, so one
team can never read or overwrite another team's scouting data.
"""
import datetime

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import UniqueConstraint, Index

db = SQLAlchemy()


def utcnow():
    """Naive UTC timestamp (matches ``TIMESTAMP WITHOUT TIME ZONE``)."""
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def short_match_label(match_key):
    """'2026qcmo_qm12' -> 'Q12', '2026qcmo_sf2m1' -> 'SF2-1', '2026qcmo_f1m2' -> 'F2'."""
    if not match_key or '_' not in match_key:
        return match_key or ''
    short = match_key.split('_', 1)[1]
    if short.startswith('qm'):
        return 'Q' + short[2:]
    if short.startswith('f') and 'm' in short:
        return 'F' + short.rsplit('m', 1)[1]
    if 'm' in short[1:]:
        head, num = short.rsplit('m', 1)
        return f"{head.upper()}-{num}"
    return short.upper()


def _iso(dt):
    return dt.isoformat() + 'Z' if dt else None


ADMIN_ROLES = ('Admin', 'Head Scout', 'Captain')
ALL_ROLES = ('Admin', 'Captain', 'Head Scout', 'Strategy Lead', 'Stand Scout',
             'Pit Scout', 'Drive Team', 'Media', 'TBD')


# Association table: which teams attend which event
event_team = db.Table(
    'event_team',
    db.Column('event_id', db.Integer, db.ForeignKey('event.id', ondelete='CASCADE'), primary_key=True),
    db.Column('team_id', db.Integer, db.ForeignKey('team.id', ondelete='CASCADE'), primary_key=True),
)


class User(db.Model):
    __tablename__ = 'user'
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    profile_picture = db.Column(db.String(255), nullable=True)
    role = db.Column(db.String(256), default='Stand Scout')  # comma separated, e.g. "Admin, Captain"
    status = db.Column(db.String(50), default='pending')     # pending | active | rejected
    team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=True, index=True)
    last_login = db.Column(db.DateTime, nullable=True)
    last_active = db.Column(db.DateTime, nullable=True, index=True)
    # Only a SHA-256 digest of the reset token is stored, never the token itself.
    reset_token = db.Column(db.String(100), nullable=True, unique=True)
    reset_token_expiry = db.Column(db.DateTime, nullable=True)
    join_date = db.Column(db.String(20), nullable=True)
    matches_scouted = db.Column(db.Integer, default=0)  # legacy, counts are computed live
    # Bumped on password change / reset: invalidates every other session.
    session_version = db.Column(db.Integer, default=0, nullable=False, server_default='0')
    notify_prefs = db.Column(db.Text, nullable=True)   # JSON, see notifications.DEFAULT_PREFS
    language = db.Column(db.String(5), nullable=True)   # 'en' / 'fr'; None = browser default

    # Partnership for "binômes"
    partner_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True)
    partner = db.relationship('User', remote_side=[id], uselist=False)

    assignments = db.relationship('ScoutAssignment', backref='user', lazy=True,
                                  cascade='all, delete-orphan')

    @property
    def roles_list(self):
        if not self.role:
            return []
        return [r.strip() for r in self.role.split(',') if r.strip()]

    def has_role(self, role_name):
        return role_name in self.roles_list

    @property
    def is_admin(self):
        """Admin, Head Scout, Captain or any '* Lead' role."""
        roles = self.roles_list
        return any(r in ADMIN_ROLES for r in roles) or any('Lead' in r for r in roles)

    @property
    def is_active_member(self):
        return self.status == 'active' and self.team_id is not None

    @property
    def first_name(self):
        return (self.name or 'Scout').split()[0]

    @property
    def initials(self):
        parts = (self.name or '?').split()
        return ''.join(p[0] for p in parts[:2]).upper()

    def to_public_dict(self):
        """Safe for any team member to see."""
        return {
            'id': self.id,
            'name': self.name,
            'profile_picture': self.profile_picture,
            'role': self.role,
            'roles': self.roles_list,
            'is_admin': self.is_admin,
            'status': self.status,
            'team_number': self.team.team_number if self.team else None,
            'last_active': _iso(self.last_active),
            'join_date': self.join_date,
            'partner_id': self.partner_id,
            'partner_name': self.partner.name if self.partner else None,
        }

    def to_dict(self, include_private=False, include_team_code=False):
        d = self.to_public_dict()
        d.update({'team_id': self.team_id})
        if include_private:
            d.update({
                'email': self.email,
                'last_login': _iso(self.last_login),
            })
        if include_team_code and self.team:
            d['team_access_code'] = self.team.access_code
        return d


class Event(db.Model):
    __tablename__ = 'event'
    id = db.Column(db.Integer, primary_key=True)
    tba_key = db.Column(db.String(50), unique=True)  # e.g. 2026qcmo
    name = db.Column(db.Text, nullable=False)
    location = db.Column(db.Text)
    date = db.Column(db.String(100))      # start date, ISO string (legacy column name)
    end_date = db.Column(db.String(20))
    year = db.Column(db.Integer, index=True)
    status = db.Column(db.String(50))

    teams = db.relationship('Team', secondary=event_team,
                            backref=db.backref('events', lazy='dynamic'))

    def to_dict(self, with_teams=False):
        d = {
            'id': self.id,
            'tba_key': self.tba_key,
            'name': self.name,
            'location': self.location,
            'date': self.date,
            'end_date': self.end_date,
            'year': self.year,
            'status': self.status,
        }
        if with_teams:
            d['teams'] = [{'number': str(t.team_number), 'nickname': t.nickname} for t in self.teams]
        return d


class Team(db.Model):
    __tablename__ = 'team'
    id = db.Column(db.Integer, primary_key=True)
    tba_key = db.Column(db.String(50), unique=True)  # e.g. frc254
    team_number = db.Column(db.Integer, unique=True, nullable=False)
    team_name = db.Column(db.Text, nullable=False)
    nickname = db.Column(db.Text)
    city = db.Column(db.String(120))
    state_prov = db.Column(db.String(120))
    country = db.Column(db.String(120))
    access_code = db.Column(db.String(50), nullable=True)  # onboarding code for this org
    # Event the org is currently scouting (used by assignments / dashboards).
    active_event_key = db.Column(db.String(50), nullable=True)

    users = db.relationship('User', backref='team', lazy=True, foreign_keys='User.team_id')

    @property
    def key(self):
        return self.tba_key or f"frc{self.team_number}"

    @property
    def display_name(self):
        return self.nickname or self.team_name or f"Team {self.team_number}"

    def to_dict(self):
        return {
            'id': self.id,
            'tba_key': self.key,
            'team_number': self.team_number,
            'team_name': self.team_name,
            'nickname': self.nickname,
        }


class PitScoutData(db.Model):
    __tablename__ = 'pit_scout_data'
    id = db.Column(db.Integer, primary_key=True)
    org_team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=True, index=True)
    team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=False, index=True)
    event_id = db.Column(db.Integer, db.ForeignKey('event.id'), nullable=False, index=True)

    drivetrain_type = db.Column(db.String(50))
    weight = db.Column(db.Float)
    motor_type = db.Column(db.String(100))
    motor_count = db.Column(db.Integer, default=4)
    dimensions_l = db.Column(db.Float)
    dimensions_w = db.Column(db.Float)
    auto_leave = db.Column(db.Boolean, default=False)
    auto_score_fuel = db.Column(db.Boolean, default=False)
    auto_collect_fuel = db.Column(db.Boolean, default=False)
    auto_climb_l1 = db.Column(db.Boolean, default=False)
    max_fuel_capacity = db.Column(db.Integer, default=50)
    climb_level = db.Column(db.String(20), default='None')       # None, L1, L2, L3
    scoring_preference = db.Column(db.String(20), default='None')
    intake_type = db.Column(db.String(20), default='None')
    auto_pickup = db.Column(db.Boolean, default=False)
    auto_coral = db.Column(db.Boolean, default=False)            # legacy
    auto_algae = db.Column(db.Boolean, default=False)            # legacy
    fits_under_trench = db.Column(db.Boolean, default=False)
    target_tower_level = db.Column(db.String(50), default='None')
    fuel_capacity = db.Column(db.Integer, default=0)
    notes = db.Column(db.Text)
    photo_path = db.Column(db.String(255))
    extra_json = db.Column(db.Text, nullable=True)   # answers to the season's custom fields

    scouter_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    __table_args__ = (
        UniqueConstraint('org_team_id', 'team_id', 'event_id', name='uq_pit_org_team_event'),
    )

    team = db.relationship('Team', foreign_keys=[team_id], backref=db.backref('pit_data', lazy=True))
    event = db.relationship('Event', backref=db.backref('pit_data', lazy=True))
    scouter = db.relationship('User', backref=db.backref('pit_data', lazy=True))

    def to_dict(self):
        return {
            'id': self.id,
            'team_id': self.team_id,
            'team_number': self.team.team_number if self.team else self.team_id,
            'team_nickname': self.team.nickname if self.team else None,
            'event_id': self.event_id,
            'drivetrain_type': self.drivetrain_type,
            'weight': self.weight,
            'motor_type': self.motor_type,
            'motor_count': self.motor_count,
            'dimensions_l': self.dimensions_l,
            'dimensions_w': self.dimensions_w,
            'auto_leave': self.auto_leave,
            'auto_score_fuel': self.auto_score_fuel,
            'auto_collect_fuel': self.auto_collect_fuel,
            'auto_climb_l1': self.auto_climb_l1,
            'max_fuel_capacity': self.max_fuel_capacity,
            'climb_level': self.climb_level,
            'scoring_preference': self.scoring_preference,
            'intake_type': self.intake_type,
            'fits_under_trench': self.fits_under_trench,
            'target_tower_level': self.target_tower_level,
            'fuel_capacity': self.fuel_capacity,
            'notes': self.notes,
            'photo_path': self.photo_path,
            'scouter_id': self.scouter_id,
            'scouter_name': self.scouter.name if self.scouter else None,
            'updated_at': _iso(self.updated_at),
        }


class MatchScoutData(db.Model):
    __tablename__ = 'match_scout_data'
    id = db.Column(db.Integer, primary_key=True)
    org_team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=True, index=True)
    team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=False, index=True)
    event_id = db.Column(db.Integer, db.ForeignKey('event.id'), nullable=False, index=True)
    # Full TBA match key, e.g. "2026qcmo_qm12" / "2026qcmo_sf2m1". Distinguishes
    # qualification and playoff matches that share the same match_number.
    match_key = db.Column(db.String(50), nullable=True)
    comp_level = db.Column(db.String(4), default='qm')
    match_number = db.Column(db.Integer, nullable=False)

    # Auto
    starting_position = db.Column(db.String(255), default='None')  # JSON {x, y}
    auto_trajectory = db.Column(db.Text, nullable=True)            # JSON array of paths
    auto_start_balls = db.Column(db.Integer, default=0)
    auto_balls_shot = db.Column(db.Integer, default=0)
    auto_balls_scored = db.Column(db.Integer, default=0)
    auto_climb = db.Column(db.String(50), default='None')

    # Teleop
    teleop_intake_speed = db.Column(db.Integer, default=3)       # 0-5
    teleop_shooter_accuracy = db.Column(db.Integer, default=3)   # 0-5
    teleop_balls_shot = db.Column(db.Integer, default=0)
    passes_bump = db.Column(db.Boolean, default=False)
    passes_trench = db.Column(db.Boolean, default=False)

    # Endgame
    endgame_climb = db.Column(db.String(50), default='None')     # None / L1 / L2 / L3

    notes = db.Column(db.Text)
    strategy_image_url = db.Column(db.String(255), nullable=True)
    extra_json = db.Column(db.Text, nullable=True)   # answers to the season's custom fields

    scouter_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    __table_args__ = (
        UniqueConstraint('org_team_id', 'event_id', 'team_id', 'match_key', name='uq_match_org_event_team_key'),
        Index('ix_match_org_event', 'org_team_id', 'event_id'),
    )

    team = db.relationship('Team', foreign_keys=[team_id], backref=db.backref('match_data', lazy=True))
    event = db.relationship('Event', backref=db.backref('match_data', lazy=True))
    scouter = db.relationship('User', backref=db.backref('match_data', lazy=True))

    @property
    def match_label(self):
        return short_match_label(self.match_key) or f"Q{self.match_number}"

    def to_dict(self):
        return {
            'id': self.id,
            'team_id': self.team_id,
            'team_number': self.team.team_number if self.team else self.team_id,
            'event_id': self.event_id,
            'match_key': self.match_key,
            'comp_level': self.comp_level or 'qm',
            'match_number': self.match_number,
            'match_label': self.match_label,
            'starting_position': self.starting_position,
            'auto_trajectory': self.auto_trajectory,
            'auto_start_balls': self.auto_start_balls,
            'auto_balls_shot': self.auto_balls_shot,
            'auto_balls_scored': self.auto_balls_scored,
            'auto_climb': self.auto_climb,
            'teleop_intake_speed': self.teleop_intake_speed,
            'teleop_shooter_accuracy': self.teleop_shooter_accuracy,
            'teleop_balls_shot': self.teleop_balls_shot,
            'passes_bump': self.passes_bump,
            'passes_trench': self.passes_trench,
            'endgame_climb': self.endgame_climb,
            'notes': self.notes,
            'strategy_image_url': self.strategy_image_url,
            'scouter_id': self.scouter_id,
            'scouter_name': self.scouter.name if self.scouter else None,
            'updated_at': _iso(self.updated_at),
        }


class ScoutAssignment(db.Model):
    __tablename__ = 'scout_assignment'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    assignment_type = db.Column(db.String(20), default='Match')  # 'Match' | 'Pit'
    event_key = db.Column(db.String(50), nullable=True, index=True)
    match_key = db.Column(db.String(50), nullable=False, default='')  # '' for pit
    team_key = db.Column(db.String(50), nullable=False)
    alliance_color = db.Column(db.String(20))
    status = db.Column(db.String(50), default='Pending')  # Pending | Completed
    created_at = db.Column(db.DateTime, default=utcnow)

    __table_args__ = (
        Index('ix_assignment_user_status', 'user_id', 'status'),
        Index('ix_assignment_match_team', 'match_key', 'team_key'),
    )

    @property
    def match_label(self):
        return short_match_label(self.match_key)

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'assignment_type': self.assignment_type,
            'event_key': self.event_key,
            'match_key': self.match_key,
            'match_label': self.match_label,
            'team_key': self.team_key,
            'team_number': self.team_key.replace('frc', '') if self.team_key else None,
            'alliance_color': self.alliance_color,
            'status': self.status,
        }


class TbaCache(db.Model):
    """Persistent cache for The Blue Alliance API (survives serverless cold starts)."""
    __tablename__ = 'tba_cache'
    path = db.Column(db.String(255), primary_key=True)
    payload = db.Column(db.Text, nullable=False)
    last_modified = db.Column(db.String(64))
    fetched_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class AuthAttempt(db.Model):
    """Used for rate limiting authentication endpoints across instances."""
    __tablename__ = 'auth_attempt'
    id = db.Column(db.Integer, primary_key=True)
    bucket = db.Column(db.String(160), nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)


class PickList(db.Model):
    """Shared alliance-selection pick list (one per team per event)."""
    __tablename__ = 'pick_list'
    id = db.Column(db.Integer, primary_key=True)
    org_team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=False)
    event_id = db.Column(db.Integer, db.ForeignKey('event.id'), nullable=True)
    year = db.Column(db.Integer, nullable=False)
    order_json = db.Column(db.Text, nullable=False, default='[]')    # [team_number, ...]
    notes_json = db.Column(db.Text, nullable=False, default='{}')    # {team_number: note}
    dnp_json = db.Column(db.Text, nullable=False, default='[]')      # do-not-pick team numbers
    picked_json = db.Column(db.Text, nullable=False, default='[]')   # already picked during selection
    updated_by = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)
    version = db.Column(db.Integer, nullable=False, default=0, server_default='0')  # bumped on every save

    __table_args__ = (UniqueConstraint('org_team_id', 'year', name='uq_picklist_org_year'),)


class LivePresence(db.Model):
    """Who is looking at a live page (e.g. the pick list) right now."""
    __tablename__ = 'live_presence'
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), primary_key=True)
    channel = db.Column(db.String(64), primary_key=True)
    seen_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class PushSubscription(db.Model):
    """A browser/device registered for Web Push notifications."""
    __tablename__ = 'push_subscription'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    endpoint = db.Column(db.Text, nullable=False, unique=True)
    p256dh = db.Column(db.String(255), nullable=False)
    auth = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class NotificationLog(db.Model):
    """One row per notification already delivered, so nothing is sent twice."""
    __tablename__ = 'notification_log'
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), primary_key=True)
    key = db.Column(db.String(120), primary_key=True)
    sent_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)


class SeasonForm(db.Model):
    """A team's scouting form for one season: custom fields and points values."""
    __tablename__ = 'season_form'
    id = db.Column(db.Integer, primary_key=True)
    org_team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=False)
    year = db.Column(db.Integer, nullable=False)
    kind = db.Column(db.String(10), nullable=False)            # 'match' or 'pit'
    config_json = db.Column(db.Text, nullable=False, default='{}', server_default='{}')
    updated_by = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    __table_args__ = (UniqueConstraint('org_team_id', 'year', 'kind', name='uq_season_form'),)
