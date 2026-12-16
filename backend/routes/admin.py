import datetime
import secrets

from flask import Blueprint, jsonify, request

import frc_api
import services
from models import ALL_ROLES, ScoutAssignment, User, db, utcnow
from security import admin_required, current_user, generate_access_code, hash_token

admin_bp = Blueprint('admin', __name__)

RESET_LINK_HOURS = 24


def _json():
    return request.get_json(silent=True) or {}


def _team_member_or_404(user_id):
    admin = current_user()
    target = db.session.get(User, user_id)
    if target is None or target.team_id != admin.team_id:
        return None
    return target


def _clean_roles(roles):
    if isinstance(roles, str):
        roles = [roles]
    roles = [str(r).strip() for r in (roles or []) if str(r).strip()]
    roles = [r for r in roles if r in ALL_ROLES or r.endswith(' Lead')]
    seen = []
    for r in roles:
        if r not in seen:
            seen.append(r)
    return seen[:6]


def _is_last_admin(target):
    if not target.is_admin:
        return False
    others = [u for u in User.query.filter_by(team_id=target.team_id, status='active').all()
              if u.id != target.id and u.is_admin]
    return not others


@admin_bp.route('/api/admin/members', methods=['GET'])
@admin_required
def get_team_members():
    admin = current_user()
    members = User.query.filter_by(team_id=admin.team_id).order_by(User.name).all()
    matches, pits = services.scouter_counts(admin)
    out = []
    for m in members:
        d = m.to_dict(include_private=True)
        d['matches_scouted'] = matches.get(m.id, 0)
        d['pit_scouted'] = pits.get(m.id, 0)
        out.append(d)
    return jsonify(out), 200


@admin_bp.route('/api/admin/approve/<int:user_id>', methods=['POST'])
@admin_required
def approve_user(user_id):
    admin = current_user()
    target = _team_member_or_404(user_id)
    if target is None:
        return jsonify({'error': 'User not found in your team'}), 404
    data = _json()
    action = data.get('action', 'approve')
    if action == 'approve':
        roles = _clean_roles(data.get('roles')) or ['Stand Scout']
        target.status = 'active'
        target.role = ', '.join(roles)
        target.join_date = target.join_date or datetime.date.today().isoformat()
    elif action in ('reject', 'remove'):
        if target.id == admin.id:
            return jsonify({'error': 'You cannot remove yourself'}), 400
        if _is_last_admin(target):
            return jsonify({'error': 'Cannot remove the last admin of the team'}), 400
        if target.partner_id:
            partner = db.session.get(User, target.partner_id)
            if partner and partner.partner_id == target.id:
                partner.partner_id = None
        ScoutAssignment.query.filter_by(user_id=target.id, status='Pending').delete()
        target.partner_id = None
        target.team_id = None
        target.status = 'rejected'
        target.session_version = (target.session_version or 0) + 1  # kick active sessions
    else:
        return jsonify({'error': 'Unknown action'}), 400
    db.session.commit()
    return jsonify({'message': f'User {action}d', 'user': target.to_dict(include_private=True)}), 200


@admin_bp.route('/api/admin/role/<int:user_id>', methods=['POST'])
@admin_required
def change_role(user_id):
    admin = current_user()
    target = _team_member_or_404(user_id)
    if target is None:
        return jsonify({'error': 'User not found in your team'}), 404
    data = _json()
    roles = _clean_roles(data.get('roles') or data.get('role'))
    if not roles:
        return jsonify({'error': 'Select at least one role'}), 400
    was_admin = target.is_admin
    previous = target.role
    target.role = ', '.join(roles)
    if was_admin and not target.is_admin and _is_last_admin_after_change(admin.team_id):
        target.role = previous
        return jsonify({'error': 'The team needs at least one admin'}), 400
    db.session.commit()
    return jsonify({'message': 'Roles updated', 'roles': target.roles_list}), 200


def _is_last_admin_after_change(team_id):
    return not any(u.is_admin for u in User.query.filter_by(team_id=team_id, status='active').all())


@admin_bp.route('/api/admin/users/<int:user_id>/partner', methods=['POST'])
@admin_required
def update_user_partner(user_id):
    admin = current_user()
    target = _team_member_or_404(user_id)
    if target is None:
        return jsonify({'error': 'User not found in your team'}), 404
    partner_id = _json().get('partner_id')
    partner_id = int(partner_id) if partner_id not in (None, '', 0, '0') else None

    def unlink(u):
        if u and u.partner_id:
            old = db.session.get(User, u.partner_id)
            if old and old.partner_id == u.id:
                old.partner_id = None
            u.partner_id = None

    unlink(target)
    if partner_id:
        if partner_id == target.id:
            return jsonify({'error': 'Cannot partner with yourself'}), 400
        partner = db.session.get(User, partner_id)
        if partner is None or partner.team_id != admin.team_id:
            return jsonify({'error': 'Partner not found in your team'}), 404
        unlink(partner)
        target.partner_id = partner.id
        partner.partner_id = target.id
    db.session.commit()
    return jsonify({'message': 'Partnership updated'}), 200


@admin_bp.route('/api/admin/users/<int:user_id>/reset-link', methods=['POST'])
@admin_required
def create_reset_link(user_id):
    """Generate a one-time password reset link that the admin hands to the member."""
    target = _team_member_or_404(user_id)
    if target is None:
        return jsonify({'error': 'User not found in your team'}), 404
    token = secrets.token_urlsafe(32)
    target.reset_token = hash_token(token)
    target.reset_token_expiry = utcnow() + datetime.timedelta(hours=RESET_LINK_HOURS)
    db.session.commit()
    url = f"{request.host_url.rstrip('/')}/reset-password?token={token}"
    return jsonify({'reset_url': url, 'expires_in_hours': RESET_LINK_HOURS}), 200


@admin_bp.route('/api/admin/team', methods=['GET', 'PUT'])
@admin_required
def team_settings():
    admin = current_user()
    team = admin.team
    if request.method == 'PUT':
        data = _json()
        if 'active_event_key' in data:
            key = (data.get('active_event_key') or '').strip().lower() or None
            if key:
                if not key[:4].isdigit() or len(key) > 30:
                    return jsonify({'error': 'Invalid event key'}), 400
                services.ensure_event(key)
            team.active_event_key = key
        if data.get('regenerate_code'):
            team.access_code = generate_access_code(team.team_number)
        db.session.commit()
    return jsonify({
        'team_number': team.team_number,
        'nickname': team.display_name,
        'access_code': team.access_code,
        'active_event_key': team.active_event_key,
    }), 200


@admin_bp.route('/api/admin/team-events', methods=['GET'])
@admin_required
def team_events():
    """Events the team is registered for in a season (for the active-event picker)."""
    admin = current_user()
    year = request.args.get('year', services.default_season(), type=int)
    evs = frc_api.get_team_events(admin.team.key, year)
    evs = sorted(evs, key=lambda e: e.get('start_date') or '')
    return jsonify([{'key': e['key'], 'name': e.get('name'), 'start_date': e.get('start_date'),
                     'end_date': e.get('end_date')} for e in evs]), 200
