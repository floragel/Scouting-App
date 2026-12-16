import time

from flask import Blueprint, jsonify, request

import frc_api
import services
from models import Event, MatchScoutData, PitScoutData, Team, db
from security import current_user, member_required

teams_bp = Blueprint('teams', __name__)


@teams_bp.route('/api/teams/<int:team_id>', methods=['GET'])
@member_required
def get_team_details(team_id):
    user = current_user()
    team = db.session.get(Team, team_id)
    if team is None:
        return jsonify({'error': 'Team not found'}), 404
    year = request.args.get('year', type=int)
    event_id = request.args.get('event_id', type=int)

    mq = services.match_query(user).filter(MatchScoutData.team_id == team.id)
    pq = services.pit_query(user).filter(PitScoutData.team_id == team.id)
    if event_id:
        mq = mq.filter(MatchScoutData.event_id == event_id)
        pq = pq.filter(PitScoutData.event_id == event_id)
    elif year:
        ids = [e.id for e in services.events_for_year(year)] or [-1]
        mq = mq.filter(MatchScoutData.event_id.in_(ids))
        pq = pq.filter(PitScoutData.event_id.in_(ids))

    matches = mq.order_by(MatchScoutData.match_number).all()
    pit = pq.order_by(PitScoutData.updated_at.desc()).first()
    stats = services.team_stats(matches).get(team.team_number)

    d = team.to_dict()
    location = ', '.join(p for p in [team.city, team.state_prov, team.country] if p)
    if not location and team.key:
        info = frc_api.get_team_info(team.key)
        location = ', '.join(p for p in [info.get('city'), info.get('state_prov'), info.get('country')] if p)
    d['location'] = location or 'Location unknown'
    if stats:
        d['stats'] = {
            'matches_played': stats['match_count'],
            'avg_auto_points': stats['auto_balls_avg'],
            'avg_teleop_points': stats['teleop_balls_avg'],
            'avg_total': stats['total_avg'],
            'consistency': stats['total_stdev'],
            'avg_speed': stats['intake_avg'],
            'avg_accuracy': stats['accuracy_avg'],
            'climb_rate': stats['climb_rate'],
            'power_score': stats['power_score'],
        }
        d['performance_profile'] = {
            'auto': min(100, stats['auto_balls_avg'] / 6 * 100),
            'teleop': min(100, stats['teleop_balls_avg'] / 15 * 100),
            'speed': min(100, stats['intake_avg'] / 5 * 100),
            'accuracy': min(100, stats['accuracy_avg'] / 5 * 100),
            'climb': stats['climb_rate'],
        }
    else:
        d['stats'] = {'matches_played': 0, 'avg_auto_points': 0, 'avg_teleop_points': 0, 'avg_total': 0,
                      'consistency': 0, 'avg_speed': 0, 'avg_accuracy': 0, 'climb_rate': 0, 'power_score': 0}
        d['performance_profile'] = {'auto': 0, 'teleop': 0, 'speed': 0, 'accuracy': 0, 'climb': 0}
    d['pit_info'] = pit.to_dict() if pit else None
    # Season's custom fields (form editor): averages / % yes / most common answer
    import season_config
    form_year = year or (db.session.get(Event, event_id).year if event_id and db.session.get(Event, event_id) else None) \
        or services.default_season()
    d['custom'] = [dict(c, source='Matches') for c in season_config.custom_summary(
        season_config.get_config(user.team_id, form_year, 'match')['fields'], matches)]
    d['custom'] += [dict(c, source='Pit') for c in season_config.custom_summary(
        season_config.get_config(user.team_id, form_year, 'pit')['fields'], [pit] if pit else [])]
    d['matches'] = []
    for m in reversed(matches):
        md = m.to_dict()
        md['total_pts'] = (m.auto_balls_scored or 0) + (m.teleop_balls_shot or 0)
        d['matches'].append(md)
    return jsonify(d), 200


@teams_bp.route('/api/team/next-matches', methods=['GET'])
@member_required
def get_team_next_matches():
    user = current_user()
    team_key = user.team.key
    event = services.active_event(user)
    if event is None or not event.tba_key:
        return jsonify({'matches': [], 'team_key': team_key, 'event': None})
    mine = frc_api.team_matches(frc_api.get_event_matches(event.tba_key), team_key)
    now = int(time.time())
    upcoming = [m for m in mine if not m.get('actual_time') and (m.get('time') or now) > now - 300]
    for m in upcoming:
        m['our_alliance'] = 'red' if team_key in m['alliances']['red']['team_keys'] else 'blue'
        m['label'] = frc_api.match_label(m)
    return jsonify({'matches': upcoming[:3], 'team_key': team_key, 'event': event.to_dict()})


@teams_bp.route('/api/team/regional-status', methods=['GET'])
@member_required
def get_team_regional_status():
    user = current_user()
    year = request.args.get('year', services.default_season(), type=int)
    team_key = user.team.key
    event = services.active_event(user, year)
    rank, record = 'N/A', None
    if event and event.tba_key:
        rankings = (frc_api.get_event_rankings(event.tba_key) or {}).get('rankings') or []
        for r in rankings:
            if r.get('team_key') == team_key:
                rank = f"#{r.get('rank')}"
                rec = r.get('record') or {}
                record = f"{rec.get('wins', 0)}-{rec.get('losses', 0)}-{rec.get('ties', 0)}"
                break
    win_rate = '—'
    sb = frc_api.statbotics_team_year(user.team.team_number, year)
    if sb:
        wr = (sb.get('record') or {}).get('winrate')
        if wr is not None:
            win_rate = f"{round(wr * 100)}%"
    return jsonify({'rank': rank, 'record': record, 'win_rate': win_rate,
                    'event_key': event.tba_key if event else None,
                    'event_name': event.name if event else 'No event this season'})


@teams_bp.route('/api/team/events', methods=['GET'])
@member_required
def get_my_team_events():
    user = current_user()
    year = request.args.get('year', services.default_season(), type=int)
    return jsonify([e['key'] for e in frc_api.get_team_events(user.team.key, year)])
