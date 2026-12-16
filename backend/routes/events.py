from flask import Blueprint, jsonify, request

import frc_api
import services
from models import Event, db
from security import member_required

events_bp = Blueprint('events', __name__)


@events_bp.route('/api/seasons', methods=['GET'])
@member_required
def get_seasons():
    return jsonify(services.seasons()), 200


@events_bp.route('/api/events_list', methods=['GET'])
@member_required
def get_events():
    year = request.args.get('year', services.default_season(), type=int)
    api_events = frc_api.get_events_for_year(year)
    if api_events:
        known = {e.tba_key: e for e in Event.query.filter(Event.year == year).all()}
        for ev in api_events:
            if ev['key'] not in known:
                services.event_from_tba(ev)
        db.session.commit()
    events = Event.query.filter(Event.year == year).order_by(Event.date).all()
    return jsonify([e.to_dict() for e in events]), 200


@events_bp.route('/api/events/<int:event_id>/teams', methods=['GET'])
@member_required
def get_event_teams(event_id):
    event = db.session.get(Event, event_id)
    if event is None:
        return jsonify({'error': 'Event not found'}), 404
    services.sync_event_teams(event)
    teams = sorted(event.teams, key=lambda t: t.team_number)
    return jsonify([t.to_dict() for t in teams]), 200
