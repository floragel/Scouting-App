from flask import Blueprint, jsonify

import frc_api
import services
from models import Event, db
from security import current_user, member_required

briefing_bp = Blueprint('briefing', __name__)


@briefing_bp.route('/api/team_matches/<int:event_id>')
@member_required
def api_team_matches(event_id):
    user = current_user()
    event = db.session.get(Event, event_id)
    if event is None or not event.tba_key:
        return jsonify({'error': 'Event not found'}), 404
    mine = frc_api.team_matches(frc_api.get_event_matches(event.tba_key), user.team.key)
    return jsonify([{'key': m['key'].split('_', 1)[1], 'name': frc_api.match_label(m),
                     'time': m.get('time') or 0, 'played': bool(m.get('actual_time'))} for m in mine])


def _intel(num, stats):
    s = stats.get(int(num))
    if not s:
        return {'team': num, 'has_data': False}
    if not s['match_count']:
        return {'team': num, 'has_data': True, 'pit_only': True,
                'drivetrain': (s['pit'] or {}).get('drivetrain') or 'Unknown'}
    strengths, weaknesses = [], []
    if s['auto_balls_avg'] > 2: strengths.append('Strong autonomous')
    elif s['auto_balls_avg'] < 0.5: weaknesses.append('Weak or no autonomous')
    if s['teleop_balls_avg'] > 10: strengths.append('High teleop scorer')
    elif s['teleop_balls_avg'] < 3: weaknesses.append('Low teleop output')
    if s['climb_rate'] > 70: strengths.append('Reliable climb')
    elif s['climb_rate'] < 20: weaknesses.append('Rarely climbs')
    if s['accuracy_avg'] > 4: strengths.append('Very accurate shooter')
    elif s['accuracy_avg'] < 2.5: weaknesses.append('Inaccurate shooter')
    if s['intake_avg'] < 2.5: weaknesses.append('Slow intake')
    if s['total_stdev'] > max(3, s['total_avg'] * 0.5): weaknesses.append('Inconsistent')
    return {
        'team': num, 'has_data': True, 'matches': s['match_count'],
        'auto_avg': round(s['auto_balls_avg'], 1), 'teleop_avg': round(s['teleop_balls_avg'], 1),
        'climb_rate': round(s['climb_rate'], 1), 'accuracy': s['accuracy_avg'],
        'strengths': strengths[:3], 'weaknesses': weaknesses[:3],
        'drivetrain': (s['pit'] or {}).get('drivetrain') or 'Unknown',
    }


@briefing_bp.route('/api/briefing/<int:event_id>/<match_key>')
@member_required
def api_briefing(event_id, match_key):
    user = current_user()
    event = db.session.get(Event, event_id)
    if event is None or not event.tba_key:
        return jsonify({'error': 'Event not found'}), 404
    if not match_key.replace('_', '').isalnum() or len(match_key) > 20:
        return jsonify({'error': 'Invalid match'}), 400
    full_key = f'{event.tba_key}_{match_key}'
    match = next((m for m in frc_api.get_event_matches(event.tba_key) if m.get('key') == full_key), None) \
        or frc_api.get_match(full_key)
    if not match or not match.get('alliances'):
        return jsonify({'error': 'Match not found on The Blue Alliance'}), 404

    red = [t.replace('frc', '') for t in match['alliances']['red']['team_keys']]
    blue = [t.replace('frc', '') for t in match['alliances']['blue']['team_keys']]
    home = str(user.team.team_number)
    color = 'red' if home in red else 'blue' if home in blue else 'neutral'
    ours, theirs = (blue, red) if color == 'blue' else (red, blue)

    # Prefer this event's data; fall back to the whole season
    stats = services.stats_for(user, [event.id])
    season = services.stats_for(user, [e.id for e in services.events_for_year(event.year)]) if event.year else {}
    merged = {**season, **{k: v for k, v in stats.items() if v['match_count']}}

    def rollup(intel):
        valid = [i for i in intel if i.get('has_data') and not i.get('pit_only')]
        if not valid:
            return {'auto': 0, 'teleop': 0, 'climb_avg': 0, 'expected': 0}
        auto = sum(i['auto_avg'] for i in valid)
        tele = sum(i['teleop_avg'] for i in valid)
        return {'auto': round(auto, 1), 'teleop': round(tele, 1), 'expected': round(auto + tele, 1),
                'climb_avg': round(sum(i['climb_rate'] for i in valid) / len(valid), 1)}

    pred = services.predict_alliances(red, blue, merged, user.team.team_number)
    p_us = pred['p_red'] if color == 'red' else (1 - pred['p_red']) if color == 'blue' else pred['p_red']
    our_intel = [_intel(t, merged) for t in ours]
    opp_intel = [_intel(t, merged) for t in theirs]
    return jsonify({
        'match_key': match_key,
        'match_label': frc_api.match_label(match),
        'our_alliance': {'color': color, 'teams': our_intel, 'totals': rollup(our_intel)},
        'opp_alliance': {'color': 'blue' if color == 'red' else 'red', 'teams': opp_intel, 'totals': rollup(opp_intel)},
        'prediction': {**pred, 'win_pct': round(100 * p_us)},
        'status': 'success',
    })


@briefing_bp.route('/api/predictions/<int:event_id>')
@member_required
def api_predictions(event_id):
    user = current_user()
    event = db.session.get(Event, event_id)
    if event is None or not event.tba_key:
        return jsonify({'error': 'Event not found'}), 404
    return jsonify(services.event_predictions(user, event))
