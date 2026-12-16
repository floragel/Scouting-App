from flask import Blueprint, jsonify, request

import services
from models import Event, Team
from security import member_required, current_user

analytics_bp = Blueprint('analytics', __name__)


def _event_ids(user):
    year = request.args.get('year', services.default_season(), type=int)
    event_id = request.args.get('event_id', type=int)
    ids = [e.id for e in services.events_for_year(year)]
    return [event_id] if event_id and event_id in ids else ids


@analytics_bp.route('/api/headscout/rankings', methods=['GET'])
@member_required
def get_rankings():
    user = current_user()
    stats = services.stats_for(user, _event_ids(user))
    ranked = sorted((s for s in stats.values() if s['match_count']), key=lambda s: s['power_score'], reverse=True)
    for i, s in enumerate(ranked, 1):
        s['rank'] = i
        s.pop('matches', None)
    return jsonify(ranked), 200


@analytics_bp.route('/api/headscout/match-report', methods=['GET'])
@member_required
def get_match_report():
    """Compare up to 6 teams (e.g. ?teams=1114,2056,254)."""
    user = current_user()
    try:
        numbers = [int(t) for t in (request.args.get('teams') or '').split(',') if t.strip()][:6]
    except ValueError:
        return jsonify({'error': 'Team numbers must be integers separated by commas'}), 400
    stats = services.stats_for(user, _event_ids(user))
    out = []
    for n in numbers:
        s = stats.get(n)
        if s:
            s = dict(s)
            s.pop('matches', None)
            out.append(s)
        else:
            out.append({'team_number': n, 'error': 'No scouting data'})
    return jsonify(out), 200
