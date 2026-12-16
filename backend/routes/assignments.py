"""Scout assignments: manual, automatic (rotation with binômes) and per-user queue."""
import time

from flask import Blueprint, jsonify, request

import frc_api
import services
from models import PitScoutData, ScoutAssignment, Team, User, db
from security import admin_required, current_user, login_required, member_required

assignments_bp = Blueprint('assignments', __name__)

MATCH_ROLES = ('Stand Scout', 'Strategy Lead')
POSITIONS = [('red', 0), ('red', 1), ('red', 2), ('blue', 0), ('blue', 1), ('blue', 2)]


def _json():
    return request.get_json(silent=True) or {}


def _event_key_for(user):
    key = (request.args.get('event_key') or _json().get('event_key') or '').strip()
    if key:
        return key
    ev = services.active_event(user)
    return ev.tba_key if ev else None


def _team_scouts(user, roles):
    members = User.query.filter_by(team_id=user.team_id, status='active').order_by(User.id).all()
    return [m for m in members if any(m.has_role(r) for r in roles)]


def _pairs(scouts):
    """Group scouts into binômes using their configured partner."""
    ids = {s.id for s in scouts}
    seen, pairs = set(), []
    for s in scouts:
        if s.id in seen:
            continue
        if s.partner_id and s.partner_id in ids and s.partner_id not in seen:
            partner = next(p for p in scouts if p.id == s.partner_id)
            pairs.append([s, partner])
            seen.update({s.id, partner.id})
        else:
            pairs.append([s])
            seen.add(s.id)
    return pairs


def _valid_member_ids(user, ids):
    try:
        ids = [int(i) for i in (ids or [])]
    except (TypeError, ValueError):
        return []
    valid = {u.id for u in User.query.filter(User.id.in_(ids or [-1]), User.team_id == user.team_id,
                                             User.status == 'active').all()}
    return [i for i in ids if i in valid]


# ─── Scout side ───────────────────────────────────────────────────────────

@assignments_bp.route('/api/user/next-assignment', methods=['GET'])
@login_required
def get_next_assignment():
    user = current_user()
    pending = ScoutAssignment.query.filter_by(user_id=user.id, status='Pending').order_by(ScoutAssignment.id).all()
    if not pending:
        return jsonify({'has_assignment': False, 'count': 0})
    # Order match assignments by schedule when we know it
    return jsonify({'has_assignment': True, 'assignment': pending[0].to_dict(), 'count': len(pending),
                    'assignments': [a.to_dict() for a in pending[:50]]})


@assignments_bp.route('/api/search-team', methods=['GET'])
@member_required
def search_team_api():
    query = (request.args.get('q') or '').strip()[:40]
    if len(query) < 1:
        return jsonify([])
    if query.isdigit():
        teams = Team.query.filter(db.cast(Team.team_number, db.String).like(f'{query}%')).order_by(Team.team_number).limit(10).all()
    else:
        teams = Team.query.filter(Team.nickname.ilike(f'%{query}%')).limit(10).all()
    return jsonify([{'id': t.id, 'number': t.team_number, 'nickname': t.nickname, 'key': t.key} for t in teams])


@assignments_bp.route('/api/event/matches', methods=['GET'])
@member_required
def get_event_matches_api():
    user = current_user()
    event_key = _event_key_for(user)
    if not event_key:
        return jsonify({'matches': [], 'total': 0, 'filtered': False, 'event_key': None})
    matches = frc_api.sorted_matches(frc_api.get_event_matches(event_key))
    total = len(matches)
    filtered = False
    if request.args.get('show_all') != 'true':
        now = int(time.time())
        upcoming = [m for m in matches if not m.get('actual_time') and (m.get('time') or 0) > now - 600]
        if upcoming:
            matches, filtered = upcoming, True
    for m in matches:
        m['label'] = frc_api.match_label(m)
    return jsonify({'matches': matches, 'total': total, 'filtered': filtered, 'event_key': event_key})


# ─── Admin: manual assignments ────────────────────────────────────────────

@assignments_bp.route('/api/admin/assignments', methods=['GET'])
@admin_required
def list_assignments():
    user = current_user()
    rows = services.assignment_query(user).order_by(ScoutAssignment.id).all()
    names = {u.id: u.name for u in User.query.filter_by(team_id=user.team_id).all()}
    out = []
    for a in rows:
        d = a.to_dict()
        d['user_name'] = names.get(a.user_id)
        out.append(d)
    return jsonify(out)


@assignments_bp.route('/api/admin/assignments', methods=['POST'])
@admin_required
def create_assignment():
    user = current_user()
    data = _json()
    ids = _valid_member_ids(user, data.get('user_ids') or ([data['user_id']] if data.get('user_id') else []))
    match_key = (data.get('match_key') or '').strip()
    team_key = (data.get('team_key') or '').strip()
    if not ids or not match_key or not team_key:
        return jsonify({'error': 'Select a scout, a match and a team'}), 400
    color = data.get('alliance_color') if data.get('alliance_color') in ('Red', 'Blue') else ''
    event_key = match_key.split('_')[0]
    for uid in ids:
        exists = ScoutAssignment.query.filter_by(user_id=uid, match_key=match_key, team_key=team_key).first()
        if not exists:
            db.session.add(ScoutAssignment(user_id=uid, match_key=match_key, team_key=team_key, event_key=event_key,
                                           alliance_color=color, assignment_type='Match', status='Pending'))
    db.session.commit()
    return jsonify({'message': f'{len(ids)} assignment(s) created'}), 201


@assignments_bp.route('/api/admin/assign-pit', methods=['POST'])
@admin_required
def create_pit_assignment():
    user = current_user()
    data = _json()
    ids = _valid_member_ids(user, data.get('user_ids') or ([data['user_id']] if data.get('user_id') else []))
    team_key = (data.get('team_key') or '').strip()
    if not ids or not team_key:
        return jsonify({'error': 'Select a scout and a team'}), 400
    event_key = _event_key_for(user)
    for uid in ids:
        db.session.add(ScoutAssignment(user_id=uid, assignment_type='Pit', match_key='', team_key=team_key,
                                       event_key=event_key, alliance_color='', status='Pending'))
    db.session.commit()
    return jsonify({'message': f'Pit assignment created for {len(ids)} scout(s)'}), 201


@assignments_bp.route('/api/admin/assignments/all', methods=['DELETE'])
@admin_required
def delete_all_assignments():
    user = current_user()
    ids = services.team_member_ids(user)
    q = ScoutAssignment.query.filter(ScoutAssignment.user_id.in_(ids))
    kind = request.args.get('type')
    if kind in ('Match', 'Pit'):
        q = q.filter(ScoutAssignment.assignment_type == kind)
    n = q.delete(synchronize_session=False)
    db.session.commit()
    return jsonify({'message': f'{n} assignment(s) revoked'})


@assignments_bp.route('/api/admin/assignments/<int:assignment_id>', methods=['DELETE'])
@admin_required
def delete_assignment(assignment_id):
    user = current_user()
    a = services.assignment_query(user).filter(ScoutAssignment.id == assignment_id).first()
    if a is None:
        return jsonify({'error': 'Assignment not found'}), 404
    db.session.delete(a)
    db.session.commit()
    return jsonify({'message': 'Assignment deleted'})


# ─── Admin: automatic assignment ──────────────────────────────────────────

def _assign_matches(user, event_key, pairs, only_upcoming=True, limit=None):
    matches = frc_api.sorted_matches(frc_api.get_event_matches(event_key))
    if only_upcoming:
        matches = [m for m in matches if not m.get('actual_time')]
    if limit:
        matches = matches[:limit]
    my_key = user.team.key
    member_ids = services.team_member_ids(user)
    existing = {(a.match_key, a.team_key) for a in ScoutAssignment.query.filter(
        ScoutAssignment.user_id.in_(member_ids), ScoutAssignment.event_key == event_key,
        ScoutAssignment.assignment_type == 'Match').all()}
    load = {tuple(p_.id for p_ in p): 0 for p in pairs}
    created, slot = 0, 0
    for m in matches:
        alliances = m.get('alliances', {})
        busy = set()
        for color, idx in POSITIONS:
            teams = alliances.get(color, {}).get('team_keys', [])
            if idx >= len(teams) or teams[idx] == my_key or (m['key'], teams[idx]) in existing:
                continue
            # Least-loaded pair that is not already scouting this match (round-robin tie break)
            candidates = [p for p in pairs if tuple(x.id for x in p) not in busy]
            if not candidates:
                break
            candidates.sort(key=lambda p: (load[tuple(x.id for x in p)], (pairs.index(p) - slot) % len(pairs)))
            pair = candidates[0]
            pid = tuple(x.id for x in pair)
            busy.add(pid)
            load[pid] += 1
            slot += 1
            for scout in pair:
                db.session.add(ScoutAssignment(user_id=scout.id, match_key=m['key'], team_key=teams[idx],
                                               event_key=event_key, alliance_color=color.capitalize(),
                                               assignment_type='Match', status='Pending'))
                created += 1
    return created


def _assign_pits(user, event_key, pairs):
    event = services.ensure_event(event_key)
    teams = sorted(frc_api.get_teams_for_event(event_key), key=lambda t: t.get('team_number') or 0)
    member_ids = services.team_member_ids(user)
    already = {a.team_key for a in ScoutAssignment.query.filter(
        ScoutAssignment.user_id.in_(member_ids), ScoutAssignment.assignment_type == 'Pit').all()}
    scouted = {p.team.key for p in services.pit_query(user).filter(PitScoutData.event_id == event.id).all() if p.team}
    todo = [t for t in teams if t['key'] != user.team.key and t['key'] not in already and t['key'] not in scouted]
    created = 0
    for i, t in enumerate(todo):
        for scout in pairs[i % len(pairs)]:
            db.session.add(ScoutAssignment(user_id=scout.id, assignment_type='Pit', match_key='',
                                           team_key=t['key'], event_key=event_key, alliance_color='',
                                           status='Pending'))
            created += 1
    return created, len(todo)


@assignments_bp.route('/api/admin/auto-assign', methods=['POST'])
@admin_required
def auto_assign():
    """Assign the next N unplayed matches (default 6) to stand scouts."""
    user = current_user()
    event_key = _event_key_for(user)
    if not event_key:
        return jsonify({'error': 'Choose the active event first (Admin Hub → Event).'}), 400
    pairs = _pairs(_team_scouts(user, MATCH_ROLES))
    if not pairs:
        return jsonify({'error': 'No active member has the Stand Scout role.'}), 400
    limit = request.args.get('limit', 6, type=int)
    created = _assign_matches(user, event_key, pairs, only_upcoming=True, limit=max(1, min(limit, 200)))
    db.session.commit()
    if not created:
        return jsonify({'error': 'No unassigned upcoming matches found (schedule not published yet?).'}), 400
    return jsonify({'success': True, 'message': f'{created} match slots assigned.'})


@assignments_bp.route('/api/admin/auto-assign-2026', methods=['POST'])
@assignments_bp.route('/api/admin/auto-assign-event', methods=['POST'])
@admin_required
def auto_assign_event():
    """Rebuild every match + pit assignment for the event with a balanced rotation."""
    user = current_user()
    event_key = _event_key_for(user)
    if not event_key:
        return jsonify({'error': 'Choose the active event first (Admin Hub → Event).'}), 400
    scouts = _team_scouts(user, MATCH_ROLES + ('Pit Scout',))
    pairs = _pairs(scouts)
    if not pairs:
        return jsonify({'error': 'No active scouts with Stand Scout or Pit Scout roles.'}), 400
    member_ids = services.team_member_ids(user)
    ScoutAssignment.query.filter(ScoutAssignment.user_id.in_(member_ids),
                                 ScoutAssignment.event_key == event_key).delete(synchronize_session=False)
    match_pairs = _pairs([s for s in scouts if any(s.has_role(r) for r in MATCH_ROLES)]) or pairs
    pit_pairs = _pairs([s for s in scouts if s.has_role('Pit Scout')]) or pairs
    created = _assign_matches(user, event_key, match_pairs, only_upcoming=True)
    pit_created, _ = _assign_pits(user, event_key, pit_pairs)
    db.session.commit()
    if not created and not pit_created:
        return jsonify({'error': f'Nothing to assign for {event_key} (schedule / team list not on TBA yet?).'}), 400
    return jsonify({'success': True,
                    'message': f'{created} match and {pit_created} pit assignments created for {len(pairs)} scout groups.'})


@assignments_bp.route('/api/admin/auto-assign-pit', methods=['POST'])
@admin_required
def auto_assign_pit():
    user = current_user()
    event_key = _event_key_for(user)
    if not event_key:
        return jsonify({'error': 'Choose the active event first (Admin Hub → Event).'}), 400
    pairs = _pairs(_team_scouts(user, ('Pit Scout',)))
    if not pairs:
        return jsonify({'error': 'No active member has the Pit Scout role.'}), 400
    created, teams = _assign_pits(user, event_key, pairs)
    db.session.commit()
    if not teams:
        return jsonify({'error': 'Every team is already assigned or scouted.'}), 400
    return jsonify({'success': True, 'message': f'{teams} teams split between {len(pairs)} scout groups.',
                    'count': created})
