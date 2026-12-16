import hmac
import os

from flask import Blueprint, jsonify, request

import notifications
from models import PushSubscription, db
from security import current_user, member_required

notify_bp = Blueprint('notify', __name__)


def _state(user):
    return {'prefs': notifications.prefs_for(user),
            'push': {'available': notifications.push_enabled(), 'public_key': notifications.vapid_public_key(),
                     'devices': PushSubscription.query.filter_by(user_id=user.id).count()},
            'lead_choices': list(notifications.LEAD_CHOICES)}


@notify_bp.route('/api/notifications', methods=['GET'])
@member_required
def poll_notifications():
    """Polled by the open app: returns notifications not delivered yet (each only once)."""
    user = current_user()
    items = notifications.take_new(user, notifications.due_for(user))
    db.session.commit()
    return jsonify({'items': items, 'enabled': notifications.prefs_for(user)['enabled']})


@notify_bp.route('/api/notifications/settings', methods=['GET', 'PUT'])
@member_required
def notification_settings():
    user = current_user()
    if request.method == 'PUT':
        notifications.save_prefs(user, request.get_json(silent=True) or {})
        db.session.commit()
    return jsonify(_state(user))


@notify_bp.route('/api/notifications/test', methods=['POST'])
@member_required
def test_notification():
    user = current_user()
    import i18n
    item = {'key': 'test', 'title': i18n.t('Notifications work'), 'body': i18n.t('You will be warned before your matches.'), 'url': '/dashboard'}
    pushed = 0
    if notifications.push_enabled():
        for sub in PushSubscription.query.filter_by(user_id=user.id).all():
            result = notifications.send_push(sub, item)
            if result == 'ok':
                pushed += 1
            elif result == 'gone':
                db.session.delete(sub)
        db.session.commit()
    return jsonify({'item': item, 'pushed': pushed})


@notify_bp.route('/api/push/subscribe', methods=['POST', 'DELETE'])
@member_required
def push_subscribe():
    user = current_user()
    data = request.get_json(silent=True) or {}
    endpoint = str(data.get('endpoint') or '')[:2000]
    if not endpoint.startswith('https://'):
        return jsonify({'error': 'Invalid subscription'}), 400
    sub = PushSubscription.query.filter_by(endpoint=endpoint).first()
    if request.method == 'DELETE':
        if sub and sub.user_id == user.id:
            db.session.delete(sub)
            db.session.commit()
        return jsonify({'ok': True})
    keys = data.get('keys') or {}
    p256dh, auth = str(keys.get('p256dh') or '')[:255], str(keys.get('auth') or '')[:255]
    if not p256dh or not auth:
        return jsonify({'error': 'Invalid subscription'}), 400
    if sub is None:
        sub = PushSubscription(user_id=user.id, endpoint=endpoint, p256dh=p256dh, auth=auth)
        db.session.add(sub)
    else:  # same browser, maybe another account signed in now
        sub.user_id, sub.p256dh, sub.auth = user.id, p256dh, auth
    db.session.commit()
    return jsonify({'ok': True})


@notify_bp.route('/api/cron/notify', methods=['GET', 'POST'])
def cron_notify():
    """Called every few minutes by a scheduler with `Authorization: Bearer $CRON_SECRET`."""
    secret = os.environ.get('CRON_SECRET', '')
    given = (request.headers.get('Authorization') or '').removeprefix('Bearer ').strip()
    if not secret or not hmac.compare_digest(given, secret):
        return jsonify({'error': 'Unauthorized'}), 401
    return jsonify(notifications.run_push_round())
