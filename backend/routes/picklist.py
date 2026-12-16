import json

from flask import Blueprint, jsonify, request

import services
from models import PickList, db
from security import admin_required, current_user

picklist_bp = Blueprint('picklist', __name__)


def _get(user, year, create=False):
    pl = PickList.query.filter_by(org_team_id=user.team_id, year=year).first()
    if pl is None and create:
        pl = PickList(org_team_id=user.team_id, year=year)
        db.session.add(pl)
    return pl


def _ints(values, limit=200):
    out = []
    for v in values or []:
        try:
            n = int(v)
        except (TypeError, ValueError):
            continue
        if n not in out:
            out.append(n)
    return out[:limit]


def serialize(pl):
    if pl is None:
        return {'order': [], 'notes': {}, 'dnp': [], 'picked': [], 'updated_at': None, 'updated_by': None}
    from models import User
    who = db.session.get(User, pl.updated_by) if pl.updated_by else None
    return {
        'order': json.loads(pl.order_json or '[]'),
        'notes': json.loads(pl.notes_json or '{}'),
        'dnp': json.loads(pl.dnp_json or '[]'),
        'picked': json.loads(pl.picked_json or '[]'),
        'updated_at': pl.updated_at.isoformat() + 'Z' if pl.updated_at else None,
        'updated_by': who.name if who else None,
    }


@picklist_bp.route('/api/picklist', methods=['GET'])
@admin_required
def get_picklist():
    user = current_user()
    year = request.args.get('year', services.default_season(), type=int)
    return jsonify(serialize(_get(user, year)))


@picklist_bp.route('/api/picklist', methods=['PUT'])
@admin_required
def save_picklist():
    user = current_user()
    data = request.get_json(silent=True) or {}
    year = int(data.get('year') or services.default_season())
    pl = _get(user, year, create=True)
    if 'order' in data:
        pl.order_json = json.dumps(_ints(data['order']))
    if 'dnp' in data:
        pl.dnp_json = json.dumps(_ints(data['dnp']))
    if 'picked' in data:
        pl.picked_json = json.dumps(_ints(data['picked']))
    if 'notes' in data and isinstance(data['notes'], dict):
        notes = {str(int(k)): str(v)[:500] for k, v in list(data['notes'].items())[:200]
                 if str(k).isdigit() and str(v).strip()}
        pl.notes_json = json.dumps(notes)
    pl.updated_by = user.id
    db.session.commit()
    return jsonify(serialize(pl))


@picklist_bp.route('/api/picklist', methods=['DELETE'])
@admin_required
def reset_picklist():
    user = current_user()
    year = request.args.get('year', services.default_season(), type=int)
    pl = _get(user, year)
    if pl:
        db.session.delete(pl)
        db.session.commit()
    return jsonify(serialize(None))
