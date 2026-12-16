"""Match & pit scouting submissions, imports (JSON / QR) and exports (CSV)."""
import csv
import io
import json
import re

from flask import Blueprint, Response, jsonify, request

import season_config
import services
from models import Event, MatchScoutData, PitScoutData, ScoutAssignment, User, db
from security import admin_required, current_user, member_required
from uploads import UploadError, upload_data_url, upload_image

scouting_bp = Blueprint('scouting', __name__)

MATCH_KEY_RE = re.compile(r'^(\d{4}[a-z0-9]+)_(qm|ef|qf|sf|f)(\d+)(?:m(\d+))?$')
CLIMB_VALUES = {'None', 'L1', 'L2', 'L3'}
MAX_NOTES = 2000


# ─── Parsing helpers ──────────────────────────────────────────────────────

def _int(val, default=0, lo=0, hi=999):
    if isinstance(val, (list, dict)) or val is None or val == '':
        return default
    try:
        return max(lo, min(hi, int(float(val))))
    except (TypeError, ValueError):
        return default


def _float(val, default=None, lo=0.0, hi=10000.0):
    try:
        return max(lo, min(hi, float(val))) if val not in (None, '') else default
    except (TypeError, ValueError):
        return default


def _bool(val):
    return val is True or val == 1 or str(val).lower() in ('true', '1', 'on', 'yes')


def _climb(val):
    v = str(val or 'None').strip()
    if v in ('N', 'none', 'No', ''):
        return 'None'
    return v if v in CLIMB_VALUES else 'None'


def _text(val, limit=MAX_NOTES):
    return str(val or '').strip()[:limit]


def _choice(val, allowed, default):
    v = str(val or '').strip()
    return v if v in allowed else default


def _set_extra(row, kind, year, raw):
    """Store validated answers to the season's custom fields (kept as-is when not sent)."""
    if raw is None:
        return
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return
    cfg = season_config.get_config(row.org_team_id, year, kind)
    row.extra_json = json.dumps(season_config.parse_answers(cfg['fields'], raw)) if cfg['fields'] else None


def parse_match_key(match_key):
    """'2026qcmo_qm12' -> ('2026qcmo', 'qm', 12); '2026qcmo_sf2m1' -> ('2026qcmo', 'sf', 1)."""
    m = MATCH_KEY_RE.match(str(match_key or '').strip())
    if not m:
        return None, 'qm', 0
    event_key, level, a, b = m.groups()
    number = int(b) if b else int(a)
    return event_key, level, number


def _scouter_for(user, claimed_id):
    """Only credit another scouter if they are in the same team."""
    try:
        claimed_id = int(claimed_id)
    except (TypeError, ValueError):
        return user.id
    if claimed_id and claimed_id != user.id:
        other = db.session.get(User, claimed_id)
        if other and other.team_id == user.team_id:
            return other.id
    return user.id


# ─── Upserts ──────────────────────────────────────────────────────────────

def upsert_match(user, match_key, team_key, fields, scouter_id=None):
    event_key, level, number = parse_match_key(match_key)
    team_number = services.team_number_from_key(team_key)
    if not event_key or not team_number or not number:
        raise ValueError('A valid match key (e.g. 2026qcmo_qm12) and team are required')
    event = services.ensure_event(event_key)
    team = services.get_or_create_team(team_number)
    row = services.match_query(user).filter_by(event_id=event.id, team_id=team.id, match_key=match_key).first()
    if row is None:
        row = MatchScoutData(org_team_id=user.team_id, event_id=event.id, team_id=team.id,
                             match_key=match_key, comp_level=level, match_number=number)
        db.session.add(row)

    sp = fields.get('starting_position')
    if isinstance(sp, dict) and 'x' in sp and 'y' in sp:
        row.starting_position = json.dumps({'x': _float(sp.get('x'), 0, 0, 1), 'y': _float(sp.get('y'), 0, 0, 1)})
    traj = fields.get('auto_trajectory')
    if isinstance(traj, list):
        row.auto_trajectory = json.dumps(traj)[:200000]

    row.auto_start_balls = _int(fields.get('auto_start_balls'), 0)
    row.auto_balls_shot = _int(fields.get('auto_balls_shot'), 0)
    row.auto_balls_scored = _int(fields.get('auto_balls_scored'), 0)
    row.auto_climb = _climb(fields.get('auto_climb'))
    row.teleop_intake_speed = _int(fields.get('teleop_intake_speed'), 3, 0, 5)
    row.teleop_shooter_accuracy = _int(fields.get('teleop_shooter_accuracy'), 3, 0, 5)
    row.teleop_balls_shot = _int(fields.get('teleop_balls_shot'), 0)
    row.passes_bump = _bool(fields.get('passes_bump'))
    row.passes_trench = _bool(fields.get('passes_trench'))
    row.endgame_climb = _climb(fields.get('endgame_climb'))
    _set_extra(row, 'match', event.year, fields.get('extra'))
    row.notes = _text(fields.get('notes'))
    row.scouter_id = scouter_id or user.id
    return row


def upsert_pit(user, team_key, event, fields, scouter_id=None):
    team_number = services.team_number_from_key(team_key)
    if not team_number:
        raise ValueError('Invalid team')
    team = services.get_or_create_team(team_number, _text(fields.get('team_name'), 100) or None)
    row = services.pit_query(user).filter_by(team_id=team.id, event_id=event.id).first()
    if row is None:
        row = PitScoutData(org_team_id=user.team_id, team_id=team.id, event_id=event.id)
        db.session.add(row)
    row.drivetrain_type = _text(fields.get('drivetrain_type'), 50) or 'Swerve'
    row.motor_type = _text(fields.get('motor_type'), 100) or None
    row.motor_count = _int(fields.get('motor_count'), 4, 0, 40)
    row.weight = _float(fields.get('weight'), None, 0, 500)
    row.dimensions_l = _float(fields.get('dimensions_l'), None, 0, 200)
    row.dimensions_w = _float(fields.get('dimensions_w'), None, 0, 200)
    row.max_fuel_capacity = _int(fields.get('max_fuel_capacity'), 0, 0, 500)
    row.climb_level = _climb(fields.get('climb_level'))
    row.scoring_preference = _choice(fields.get('scoring_preference'), {'Low', 'High', 'Both', 'None'}, 'Both')
    row.intake_type = _choice(fields.get('intake_type'), {'Ground', 'Chute', 'Both', 'None'}, 'Both')
    row.auto_leave = _bool(fields.get('auto_leave'))
    row.auto_score_fuel = _bool(fields.get('auto_score_fuel'))
    row.auto_collect_fuel = _bool(fields.get('auto_collect_fuel'))
    row.auto_climb_l1 = _bool(fields.get('auto_climb_l1'))
    row.auto_pickup = _bool(fields.get('auto_pickup'))
    _set_extra(row, 'pit', event.year, fields.get('extra'))
    row.notes = _text(fields.get('notes'))
    row.scouter_id = scouter_id or user.id
    return row


def _complete_assignments(user, match_key, team_key, kind):
    """Remove the pending assignments of this slot for the user's team (both binôme members)."""
    ids = services.team_member_ids(user)
    q = ScoutAssignment.query.filter(ScoutAssignment.user_id.in_(ids), ScoutAssignment.team_key == team_key,
                                     ScoutAssignment.assignment_type == kind)
    if kind == 'Match':
        q = q.filter(ScoutAssignment.match_key == match_key)
    q.delete(synchronize_session=False)


def _get_own_assignment(user, assignment_id):
    if not assignment_id:
        return None
    try:
        a = db.session.get(ScoutAssignment, int(assignment_id))
    except (TypeError, ValueError):
        return None
    if a is None:
        return None
    owner = db.session.get(User, a.user_id)
    if a.user_id != user.id and not (user.is_admin and owner and owner.team_id == user.team_id):
        return None
    return a


# ─── Web submissions ──────────────────────────────────────────────────────

@scouting_bp.route('/api/submit-match-scout', methods=['POST'])
@member_required
def submit_match_scout_web():
    """Idempotent: re-submitting the same match/team updates the row.

    Works with or without an assignment, so offline-queued submissions can be
    replayed after the assignment was already completed by the binôme partner.
    """
    user = current_user()
    data = request.get_json(silent=True) or {}
    assignment = _get_own_assignment(user, data.get('assignment_id'))
    match_key = (assignment.match_key if assignment else data.get('match_key') or '').strip()
    team_key = (assignment.team_key if assignment else data.get('team_key') or '').strip()
    if data.get('assignment_id') and assignment is None and not (match_key and team_key):
        return jsonify({'error': 'Assignment not found. It may already be completed.'}), 404
    try:
        row = upsert_match(user, match_key, team_key, data)
        _complete_assignments(user, match_key, team_key, 'Match')
        db.session.commit()
    except ValueError as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400
    return jsonify({'success': True, 'message': 'Match data saved', 'match_id': row.id})


@scouting_bp.route('/api/submit-pit-scout', methods=['POST'])
@member_required
def submit_pit_scout_web():
    user = current_user()
    # multipart form (with photo) or JSON (replayed from the offline queue, no photo)
    form = request.form if request.form else (request.get_json(silent=True) or {})
    assignment = _get_own_assignment(user, form.get('assignment_id'))
    team_key = (assignment.team_key if assignment else form.get('team_key') or '').strip()
    if not team_key:
        return jsonify({'error': 'Missing team'}), 400
    event_key = (assignment.event_key if assignment and assignment.event_key else form.get('event_key'))
    event = services.ensure_event(event_key) if event_key else services.active_event(user)
    if event is None:
        return jsonify({'error': 'No active event. An admin must choose the active event in the Admin Hub.'}), 400

    fields = {
        'team_name': form.get('team_name'),
        'drivetrain_type': form.get('drivetrain_type'),
        'motor_type': form.get('motor_type'),
        'motor_count': form.get('motor_count'),
        'weight': form.get('weight'),
        'dimensions_l': form.get('dim_l'),
        'dimensions_w': form.get('dim_w'),
        'max_fuel_capacity': form.get('max_fuel'),
        'climb_level': form.get('climb_level'),
        'scoring_preference': form.get('scoring_pref'),
        'intake_type': form.get('intake_type'),
        'auto_leave': form.get('auto_leave'),
        'auto_score_fuel': form.get('auto_score_fuel'),
        'auto_collect_fuel': form.get('auto_collect_fuel'),
        'auto_climb_l1': form.get('auto_climb_l1'),
        'auto_pickup': form.get('auto_pickup'),
        'extra': form.get('extra'),
        'notes': form.get('notes'),
    }
    try:
        row = upsert_pit(user, team_key, event, fields)
        photo = request.files.get('photo')
        if photo and photo.filename:
            try:
                row.photo_path = upload_image(photo, 'pit_photos', f'{event.tba_key}_{team_key}', overwrite=True)
            except UploadError as e:
                db.session.rollback()
                return jsonify({'error': f'Photo: {e}'}), 400
        _complete_assignments(user, None, team_key, 'Pit')
        db.session.commit()
    except ValueError as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400
    return jsonify({'success': True, 'message': 'Pit data saved'})


@scouting_bp.route('/api/match-scout/upload-strategy', methods=['POST'])
@member_required
def upload_strategy():
    user = current_user()
    data = request.get_json(silent=True) or {}
    row = services.match_query(user).filter_by(id=data.get('match_id')).first()
    if row is None:
        return jsonify({'error': 'Match not found'}), 404
    try:
        row.strategy_image_url = upload_data_url(data.get('image_data'), 'strategies', f'strategy_{row.org_team_id}_{row.id}')
    except UploadError as e:
        return jsonify({'error': str(e)}), 400
    db.session.commit()
    return jsonify({'message': 'Strategy saved', 'url': row.strategy_image_url}), 200


# ─── Imports (offline JSON files / QR scans) ──────────────────────────────

def _import_item(user, data, fallback_event):
    meta = data.get('metadata') or {}
    team_key = meta.get('team_key')
    if not team_key:
        raise ValueError('missing team_key')
    scouter = _scouter_for(user, meta.get('scouter_id') or meta.get('scout_id'))

    if data.get('technical_specs') is not None or data.get('game_compliance') is not None:
        ts = data.get('technical_specs') or {}
        gc = data.get('game_compliance') or {}
        auto = data.get('autonomous') or {}
        dims = ts.get('dimensions') or {}
        event = services.ensure_event(meta.get('event_key')) if meta.get('event_key') else fallback_event
        if event is None:
            raise ValueError('no active event for pit data')
        upsert_pit(user, team_key, event, {
            'team_name': meta.get('team_name'),
            'drivetrain_type': ts.get('drivetrain'), 'motor_type': ts.get('motor_type'),
            'motor_count': ts.get('motor_count'), 'weight': ts.get('weight_lbs'),
            'dimensions_l': dims.get('length_in'), 'dimensions_w': dims.get('width_in'),
            'max_fuel_capacity': gc.get('max_fuel_capacity'), 'climb_level': gc.get('climb_level'),
            'intake_type': gc.get('intake_type'), 'scoring_preference': gc.get('scoring_preference'),
            'auto_leave': auto.get('leave_starting_line'), 'auto_score_fuel': auto.get('score_fuel_hub'),
            'auto_collect_fuel': auto.get('collect_extra_fuel'), 'auto_climb_l1': auto.get('climb_tower_l1'),
            'notes': (data.get('analysis') or {}).get('notes') or data.get('notes'),
            'extra': data.get('custom'),
        }, scouter)
        return 'pit'

    auto = data.get('autonomous') or {}
    tele = data.get('teleop') or {}
    end = data.get('endgame') or {}
    upsert_match(user, meta.get('match_key'), team_key, {
        'starting_position': auto.get('starting_position'), 'auto_trajectory': auto.get('trajectory'),
        'auto_start_balls': auto.get('start_balls'), 'auto_balls_shot': auto.get('balls_shot'),
        'auto_balls_scored': auto.get('balls_scored'), 'auto_climb': auto.get('climb'),
        'teleop_intake_speed': tele.get('intake_speed'), 'teleop_shooter_accuracy': tele.get('shooter_accuracy'),
        'teleop_balls_shot': tele.get('balls_shot'), 'passes_bump': tele.get('passes_bump'),
        'passes_trench': tele.get('passes_trench'), 'endgame_climb': end.get('climb'),
        'notes': data.get('notes'), 'extra': data.get('custom'),
    }, scouter)
    return 'match'


@scouting_bp.route('/api/import-scout-data', methods=['POST'])
@admin_required
def import_scout_data():
    """Import a list of exported JSON / decoded QR payloads (upsert, safe to retry)."""
    user = current_user()
    items = request.get_json(silent=True)
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list) or len(items) > 500:
        return jsonify({'success': False, 'error': 'Expected a list of up to 500 items'}), 400

    fallback_event = services.active_event(user)
    imported, errors = 0, []
    for i, item in enumerate(items):
        data = item.get('data') if isinstance(item, dict) and 'data' in item else item
        if not isinstance(data, dict):
            errors.append(f'Item {i + 1}: invalid format')
            continue
        try:
            with db.session.begin_nested():
                _import_item(user, data, fallback_event)
            imported += 1
        except Exception as e:  # keep importing the rest
            errors.append(f"Item {i + 1} ({(data.get('metadata') or {}).get('team_key', '?')}): {e}")
    db.session.commit()
    return jsonify({'success': True, 'imported_count': imported, 'errors': errors})


@scouting_bp.route('/api/manual-match', methods=['POST'])
@member_required
def manual_match():
    """Enter a match without an assignment (event key + match + team)."""
    user = current_user()
    data = request.get_json(silent=True) or {}
    event_key = (data.get('event_key') or (user.team.active_event_key if user.team else '') or '').strip()
    level = _choice(data.get('comp_level'), {'qm', 'sf', 'f'}, 'qm')
    number = _int(data.get('match_number'), 0, 1, 999)
    if not event_key or not number:
        return jsonify({'error': 'Event and match number are required'}), 400
    match_key = f'{event_key}_{level}{number}' if level == 'qm' else \
        f"{event_key}_{level}{_int(data.get('set_number'), 1, 1, 20)}m{number}"
    try:
        row = upsert_match(user, match_key, f"frc{_int(data.get('team_number'), 0, 1, 99999)}", data)
        db.session.commit()
    except ValueError as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400
    return jsonify({'success': True, 'match_id': row.id, 'match_key': match_key})


# ─── Edit / delete (admins) ───────────────────────────────────────────────

@scouting_bp.route('/api/match-data/<int:row_id>', methods=['DELETE'])
@admin_required
def delete_match_row(row_id):
    row = services.match_query(current_user()).filter_by(id=row_id).first_or_404()
    db.session.delete(row)
    db.session.commit()
    return jsonify({'message': 'Deleted'})


@scouting_bp.route('/api/pit-data/<int:row_id>', methods=['DELETE'])
@admin_required
def delete_pit_row(row_id):
    row = services.pit_query(current_user()).filter_by(id=row_id).first_or_404()
    db.session.delete(row)
    db.session.commit()
    return jsonify({'message': 'Deleted'})


# ─── CSV export ───────────────────────────────────────────────────────────

def _with_custom(user, year, kind, header, data, rows):
    """Add one column per custom field of the season (or one JSON column for all seasons)."""
    if year:
        fields = season_config.get_config(user.team_id, year, kind)['fields']
        if not fields:
            return header, data
        header = header + [f['id'] for f in fields]
        for line, r in zip(data, rows):
            a = season_config.answers_of(r)
            line.extend(int(v) if isinstance(v, bool) else v for v in (a.get(f['id'], '') for f in fields))
        return header, data
    if any(r.extra_json for r in rows):
        header = header + ['custom']
        for line, r in zip(data, rows):
            line.append(r.extra_json or '')
    return header, data


def _csv_response(filename, header, rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    for r in rows:
        # Neutralise spreadsheet formula injection
        w.writerow([("'" + c) if isinstance(c, str) and c[:1] in ('=', '+', '-', '@') else c for c in r])
    return Response(buf.getvalue(), mimetype='text/csv',
                    headers={'Content-Disposition': f'attachment; filename="{filename}"'})


@scouting_bp.route('/api/export/matches.csv')
@member_required
def export_matches():
    user = current_user()
    year = request.args.get('year', type=int)
    q = services.match_query(user).join(Event, MatchScoutData.event_id == Event.id)
    if year:
        q = q.filter(Event.year == year)
    rows = q.order_by(Event.date, MatchScoutData.match_number).all()
    header = ['event', 'match_key', 'match', 'team', 'auto_start', 'auto_shot', 'auto_scored', 'auto_climb',
              'intake_speed', 'accuracy', 'teleop_shot', 'bump', 'trench', 'endgame_climb', 'notes', 'scouter']
    data = [[m.event.tba_key if m.event else '', m.match_key or '', m.match_label,
             m.team.team_number if m.team else '', m.auto_start_balls, m.auto_balls_shot, m.auto_balls_scored,
             m.auto_climb, m.teleop_intake_speed, m.teleop_shooter_accuracy, m.teleop_balls_shot,
             int(bool(m.passes_bump)), int(bool(m.passes_trench)), m.endgame_climb, m.notes or '',
             m.scouter.name if m.scouter else ''] for m in rows]
    header, data = _with_custom(user, year, 'match', header, data, rows)
    return _csv_response(f'match_scouting_{year or "all"}.csv', header, data)


@scouting_bp.route('/api/export/pits.csv')
@member_required
def export_pits():
    user = current_user()
    year = request.args.get('year', type=int)
    q = services.pit_query(user).join(Event, PitScoutData.event_id == Event.id)
    if year:
        q = q.filter(Event.year == year)
    header = ['event', 'team', 'drivetrain', 'motors', 'motor_count', 'weight_lbs', 'length_in', 'width_in',
              'max_fuel', 'climb_level', 'intake', 'scoring', 'auto_leave', 'auto_score', 'auto_collect',
              'auto_climb_l1', 'notes', 'photo', 'scouter']
    pits = q.all()
    data = [[p.event.tba_key if p.event else '', p.team.team_number if p.team else '', p.drivetrain_type,
             p.motor_type, p.motor_count, p.weight, p.dimensions_l, p.dimensions_w, p.max_fuel_capacity,
             p.climb_level, p.intake_type, p.scoring_preference, int(bool(p.auto_leave)),
             int(bool(p.auto_score_fuel)), int(bool(p.auto_collect_fuel)), int(bool(p.auto_climb_l1)),
             p.notes or '', p.photo_path or '', p.scouter.name if p.scouter else ''] for p in pits]
    header, data = _with_custom(user, year, 'pit', header, data, pits)
    return _csv_response(f'pit_scouting_{year or "all"}.csv', header, data)


# ─── Season form configuration ────────────────────────────────────────────

@scouting_bp.route('/api/season-form', methods=['GET'])
@member_required
def get_season_form():
    user = current_user()
    year = request.args.get('year', services.default_season(), type=int)
    kind = request.args.get('kind', 'match')
    if kind not in season_config.KINDS:
        return jsonify({'error': 'Unknown form'}), 400
    return jsonify({'year': year, 'kind': kind, 'config': season_config.get_config(user.team_id, year, kind)})


@scouting_bp.route('/api/season-form', methods=['PUT'])
@admin_required
def put_season_form():
    user = current_user()
    data = request.get_json(silent=True) or {}
    kind = data.get('kind')
    try:
        year = int(data.get('year'))
        if kind not in season_config.KINDS or not 1992 <= year <= 2100:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({'error': 'Invalid season or form'}), 400
    clean = season_config.save_config(user, year, kind, data.get('config'))
    db.session.commit()
    return jsonify({'year': year, 'kind': kind, 'config': clean})
