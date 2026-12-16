"""What to notify each user about, and how to deliver it.

Two delivery paths share the same logic and the same "already sent" log:
* the app polls GET /api/notifications while it is open (or in a background tab);
* if VAPID keys are configured, POST /api/cron/notify (called every few minutes by a
  scheduler) sends real Web Push notifications, which also reach a closed PWA.
"""
import datetime
import json
import logging
import os
import time

import frc_api
import i18n
import services
from models import NotificationLog, PushSubscription, ScoutAssignment, User, db, utcnow

log = logging.getLogger('scouting.notify')

DEFAULT_PREFS = {
    'enabled': False,          # turned on from the profile page (needs browser permission)
    'lead_minutes': 5,         # how long before a match
    'my_assignments': True,    # "your match to scout starts soon" + "new assignment"
    'our_matches': False,      # our robot's next match (drive team, pit crew)
    'join_requests': True,     # admins: someone wants to join
}
LEAD_CHOICES = (3, 5, 10, 15)


def prefs_for(user):
    try:
        p = json.loads(user.notify_prefs or '{}')
    except ValueError:
        p = {}
    out = {**DEFAULT_PREFS, **{k: v for k, v in p.items() if k in DEFAULT_PREFS}}
    if out['lead_minutes'] not in LEAD_CHOICES:
        out['lead_minutes'] = 5
    return out


def save_prefs(user, data):
    p = prefs_for(user)
    for k in ('enabled', 'my_assignments', 'our_matches', 'join_requests'):
        if k in data:
            p[k] = bool(data[k])
    if 'lead_minutes' in data:
        try:
            if int(data['lead_minutes']) in LEAD_CHOICES:
                p['lead_minutes'] = int(data['lead_minutes'])
        except (TypeError, ValueError):
            pass
    user.notify_prefs = json.dumps(p)
    return p


def _match_time(m):
    return m.get('predicted_time') or m.get('time') or 0


def due_for(user, now=None):
    """Notifications that are due for this user right now: [{key, title, body, url}]."""
    p = prefs_for(user)
    if not p['enabled'] or not user.is_active_member:
        return []
    now = now or time.time()
    lead = p['lead_minutes'] * 60
    out = []
    event = services.active_event(user)
    matches = frc_api.get_event_matches(event.tba_key) if event and event.tba_key else []
    by_key = {m['key']: m for m in matches}

    if p['my_assignments']:
        pending = ScoutAssignment.query.filter_by(user_id=user.id, status='Pending').all()
        fresh = [a for a in pending if a.created_at and (utcnow() - a.created_at).total_seconds() < 7200]
        if len(fresh) == 1:
            a = fresh[0]
            body = (f'You were assigned {a.match_label} · team {a.team_key[3:]}.' if a.assignment_type == 'Match'
                    else f'You were assigned the pit of team {a.team_key[3:]}.')
            out.append({'key': f'new:{a.id}', 'title': 'New scouting assignment', 'body': body,
                        'url': f'/match-scout/{a.id}' if a.assignment_type == 'Match' else f'/pit-scout/{a.id}'})
        elif fresh:   # one grouped alert after a bulk auto-assign
            out.append({'key': f'new:batch:{max(a.id for a in fresh)}', 'title': f'{len(fresh)} new scouting assignments',
                        'body': 'Open the dashboard to see your schedule.', 'url': '/dashboard'})
        for a in pending:
            m = by_key.get(a.match_key)
            t = _match_time(m) if m else 0
            if a.assignment_type == 'Match' and m and not m.get('actual_time') and 0 < t - now <= lead:
                mins = max(1, round((t - now) / 60))
                out.append({'key': f'soon:{a.id}', 'title': f'{a.match_label} starts in {mins} min',
                            'body': f'Watch team {a.team_key[3:]} on the {(a.alliance_color or "").lower() or "?"} alliance.',
                            'url': f'/match-scout/{a.id}'})

    if p['our_matches'] and user.team:
        for m in frc_api.team_matches(matches, user.team.key):
            t = _match_time(m)
            if not m.get('actual_time') and 0 < t - now <= max(lead, 15 * 60):
                mins = max(1, round((t - now) / 60))
                label = frc_api.match_label(m)
                out.append({'key': f'ours:{m["key"]}', 'title': f'Our match {label} in {mins} min',
                            'body': 'Open the match briefing for partners and opponents.',
                            'url': f'/drive-team-briefing?match={m["key"].split("_", 1)[1]}'})
                break

    if p['join_requests'] and user.is_admin:
        for r in User.query.filter_by(team_id=user.team_id, status='pending').all():
            out.append({'key': f'join:{r.id}', 'title': 'New join request', 'body': f'{r.name} wants to join the team.',
                        'url': '/admin-hub'})
    lang = user.language if user.language in i18n.LANGS else i18n.DEFAULT
    for item in out:
        item['title'], item['body'] = i18n.t(item['title'], lang), i18n.t(item['body'], lang)
    return out


def take_new(user, items):
    """Keep only items never delivered to this user, and log them as delivered."""
    if not items:
        return []
    sent = {k for (k,) in db.session.query(NotificationLog.key).filter(
        NotificationLog.user_id == user.id, NotificationLog.key.in_([i['key'] for i in items])).all()}
    fresh = [i for i in items if i['key'] not in sent]
    for i in fresh:
        db.session.add(NotificationLog(user_id=user.id, key=i['key'], sent_at=utcnow()))
    return fresh


def prune_log(days=14):
    cut = utcnow() - datetime.timedelta(days=days)
    NotificationLog.query.filter(NotificationLog.sent_at < cut).delete(synchronize_session=False)


# ─── Web Push ──────────────────────────────────────────────────────────────

def vapid_public_key():
    return os.environ.get('VAPID_PUBLIC_KEY') or None


def push_enabled():
    return bool(os.environ.get('VAPID_PUBLIC_KEY') and os.environ.get('VAPID_PRIVATE_KEY'))


def send_push(sub, payload):
    """Returns 'ok', 'gone' (browser unsubscribed: delete it) or 'error' (retry later)."""
    from pywebpush import WebPushException, webpush
    try:
        webpush(subscription_info={'endpoint': sub.endpoint, 'keys': {'p256dh': sub.p256dh, 'auth': sub.auth}},
                data=json.dumps(payload),
                vapid_private_key=os.environ['VAPID_PRIVATE_KEY'],
                vapid_claims={'sub': os.environ.get('VAPID_SUBJECT', 'mailto:admin@example.com')},
                ttl=600, timeout=8)
        return 'ok'
    except WebPushException as e:
        status = getattr(e.response, 'status_code', None)
        log.info('push failed (%s)', status)
        return 'gone' if status in (404, 410) else 'error'
    except Exception as e:  # network error, bad keys...: keep the subscription, try next round
        log.warning('push error: %s', e)
        return 'error'


def run_push_round():
    """Send due notifications to every user with a push subscription."""
    if not push_enabled():
        return {'sent': 0, 'users': 0, 'disabled': True}
    sent = users = 0
    user_ids = {uid for (uid,) in db.session.query(PushSubscription.user_id).distinct().all()}
    for uid in user_ids:
        user = db.session.get(User, uid)
        if user is None:
            continue
        users += 1
        fresh = take_new(user, due_for(user))
        for sub in PushSubscription.query.filter_by(user_id=uid).all():
            for item in fresh:
                result = send_push(sub, item)
                if result == 'gone':
                    db.session.delete(sub)
                    break
                sent += result == 'ok'
    prune_log()
    db.session.commit()
    return {'sent': sent, 'users': users}
