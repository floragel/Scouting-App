"""Shared business logic: data scoping, event resolution and statistics."""
import datetime
import json

from sqlalchemy import func

import frc_api
from models import (Event, MatchScoutData, PitScoutData, ScoutAssignment, Team, User, db)

SEASONS_BACK = 4


def seasons():
    now = datetime.date.today().year
    top = max(now, frc_api.current_season() if frc_api.is_configured() else now)
    return list(range(top, top - SEASONS_BACK, -1))


def default_season():
    return seasons()[0]


# ─── Scoping ──────────────────────────────────────────────────────────────

def match_query(user):
    """MatchScoutData visible to ``user`` (their organisation's data only)."""
    return MatchScoutData.query.filter(MatchScoutData.org_team_id == user.team_id)


def pit_query(user):
    return PitScoutData.query.filter(PitScoutData.org_team_id == user.team_id)


def team_member_ids(user):
    return [uid for (uid,) in db.session.query(User.id).filter(User.team_id == user.team_id).all()]


def assignment_query(user):
    """Assignments that belong to members of the user's team."""
    return ScoutAssignment.query.join(User, ScoutAssignment.user_id == User.id).filter(
        User.team_id == user.team_id)


# ─── Teams & events ───────────────────────────────────────────────────────

def get_or_create_team(team_number, nickname=None):
    team_number = int(team_number)
    team = Team.query.filter_by(team_number=team_number).first()
    if team is None:
        team = Team(team_number=team_number, tba_key=f"frc{team_number}",
                    team_name=nickname or f"Team {team_number}", nickname=nickname)
        db.session.add(team)
        db.session.flush()
    else:
        if not team.tba_key:
            team.tba_key = f"frc{team_number}"
        if nickname and not team.nickname:
            team.nickname = nickname
    return team


def team_number_from_key(team_key):
    digits = ''.join(ch for ch in str(team_key or '') if ch.isdigit())
    return int(digits) if digits else None


def event_from_tba(ev):
    """Upsert an Event from a TBA simple event dict."""
    event = Event.query.filter_by(tba_key=ev['key']).first()
    location = ', '.join(p for p in [ev.get('city'), ev.get('state_prov'), ev.get('country')] if p)
    if event is None:
        event = Event(tba_key=ev['key'], name=ev.get('name') or ev['key'])
        db.session.add(event)
    event.name = ev.get('name') or event.name
    event.location = location or event.location
    event.date = ev.get('start_date') or event.date
    event.end_date = ev.get('end_date') or event.end_date
    event.year = ev.get('year') or event_year(ev['key'])
    event.status = event_status(event.date, event.end_date)
    return event


def event_year(event_key):
    head = str(event_key or '')[:4]
    return int(head) if head.isdigit() else None


def event_status(start, end):
    try:
        today = datetime.date.today()
        s = datetime.date.fromisoformat(start) if start else None
        e = datetime.date.fromisoformat(end) if end else s
        if s and e:
            if today < s:
                return 'upcoming'
            if today > e:
                return 'completed'
            return 'ongoing'
    except ValueError:
        pass
    return 'unknown'


def ensure_event(event_key):
    """Return the Event for a TBA key, creating it from TBA if needed."""
    if not event_key:
        return None
    event = Event.query.filter_by(tba_key=event_key).first()
    if event is None:
        ev = frc_api.get_event(event_key)
        if ev:
            event = event_from_tba(ev)
        else:
            event = Event(tba_key=event_key, name=f"Event {event_key}", year=event_year(event_key))
            db.session.add(event)
        db.session.flush()
    return event


def sync_event_teams(event):
    """Make sure the event's team roster is in the DB (from TBA)."""
    if not event or not event.tba_key:
        return
    api_teams = frc_api.get_teams_for_event(event.tba_key)
    if not api_teams:
        return
    existing = {t.team_number for t in event.teams}
    changed = False
    for t in api_teams:
        num = t.get('team_number')
        if not num:
            continue
        team = get_or_create_team(num, t.get('nickname'))
        team.team_name = t.get('name') or team.team_name
        team.city = t.get('city') or team.city
        team.state_prov = t.get('state_prov') or team.state_prov
        team.country = t.get('country') or team.country
        if num not in existing:
            event.teams.append(team)
            changed = True
    if changed:
        db.session.commit()


def active_event(user, year=None):
    """The event the user's team is currently scouting.

    Priority: the admin-chosen ``active_event_key`` -> the team's ongoing /
    most recent TBA event of the season -> any local event of that season.
    """
    team = user.team if user else None
    if team and team.active_event_key and (year is None or event_year(team.active_event_key) == year):
        return ensure_event(team.active_event_key)

    year = year or default_season()
    if team:
        evs = frc_api.get_team_events(team.key, year)
        if evs:
            today = datetime.date.today().isoformat()
            ongoing = [e for e in evs if (e.get('start_date') or '') <= today <= (e.get('end_date') or '')]
            upcoming = sorted([e for e in evs if (e.get('start_date') or '') > today], key=lambda e: e.get('start_date'))
            past = sorted([e for e in evs if (e.get('end_date') or '') < today], key=lambda e: e.get('end_date'), reverse=True)
            pick = (ongoing or upcoming or past or evs)[0]
            ev = event_from_tba(pick)
            db.session.commit()
            return ev
    return Event.query.filter(Event.year == year).order_by(Event.date.desc()).first()


def events_for_year(year):
    return Event.query.filter(Event.year == year).order_by(Event.date.desc()).all()


# ─── Statistics ───────────────────────────────────────────────────────────

def _climb_points(level):
    return {'L1': 1, 'L2': 2, 'L3': 3}.get(str(level or 'None').strip(), 0)


def _climbed(level):
    return str(level or 'None').strip() not in ('None', '', 'none', 'N/A')


def _stdev(values):
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    return (sum((v - mean) ** 2 for v in values) / (len(values) - 1)) ** 0.5


def team_stats(matches, pits=None):
    """Aggregate match rows into per-team statistics keyed by team number."""
    out = {}
    for m in matches:
        num = m.team.team_number if m.team else m.team_id
        s = out.setdefault(num, {
            'team_number': num,
            'nickname': m.team.nickname if m.team else None,
            'match_count': 0, 'auto_scored': [], 'auto_shot': [], 'teleop_shot': [],
            'accuracy': [], 'intake': [], 'climbs': 0, 'climb_pts': 0, 'auto_climbs': 0,
            'bump': 0, 'trench': 0, 'matches': [], 'pit': None,
        })
        s['match_count'] += 1
        s['auto_scored'].append(m.auto_balls_scored or 0)
        s['auto_shot'].append(m.auto_balls_shot or 0)
        s['teleop_shot'].append(m.teleop_balls_shot or 0)
        s['accuracy'].append(m.teleop_shooter_accuracy or 0)
        s['intake'].append(m.teleop_intake_speed or 0)
        if _climbed(m.endgame_climb):
            s['climbs'] += 1
            s['climb_pts'] += _climb_points(m.endgame_climb)
        if _climbed(m.auto_climb):
            s['auto_climbs'] += 1
        s['bump'] += 1 if m.passes_bump else 0
        s['trench'] += 1 if m.passes_trench else 0
        s['matches'].append({
            'id': m.id,
            'number': m.match_number,
            'label': m.match_label,
            'match_key': m.match_key,
            'auto': m.auto_balls_scored or 0,
            'tele': m.teleop_balls_shot or 0,
            'accuracy': m.teleop_shooter_accuracy or 0,
            'climb': m.endgame_climb or 'None',
            'notes': m.notes or '',
            'scouter': m.scouter.name if m.scouter else None,
            'starting_position': m.starting_position or 'None',
            'auto_trajectory': m.auto_trajectory,
            'strategy_url': m.strategy_image_url or '',
        })

    result = {}
    for num, s in out.items():
        n = s['match_count'] or 1
        avg = lambda xs: round(sum(xs) / n, 2)  # noqa: E731
        totals = [a + t for a, t in zip(s['auto_scored'], s['teleop_shot'])]
        auto_shot_total = sum(s['auto_shot'])
        result[num] = {
            'team_number': num,
            'nickname': s['nickname'],
            'match_count': s['match_count'],
            'auto_balls_avg': avg(s['auto_scored']),
            'teleop_balls_avg': avg(s['teleop_shot']),
            'total_avg': avg(totals),
            'total_stdev': round(_stdev(totals), 2),
            'max_total': max(totals) if totals else 0,
            'accuracy_avg': avg(s['accuracy']),
            'intake_avg': avg(s['intake']),
            'auto_accuracy_pct': round(100 * sum(s['auto_scored']) / auto_shot_total, 1) if auto_shot_total else None,
            'climb_rate': round(100 * s['climbs'] / n, 1),
            'climb_points_avg': round(s['climb_pts'] / n, 2),
            'auto_climb_rate': round(100 * s['auto_climbs'] / n, 1),
            'bump_rate': round(100 * s['bump'] / n, 1),
            'trench_rate': round(100 * s['trench'] / n, 1),
            # Recent form: average of the last 3 matches vs overall
            'recent_total_avg': round(sum(totals[-3:]) / len(totals[-3:]), 2) if totals else 0,
            'matches': sorted(s['matches'], key=lambda x: x['number']),
            'pit': None,
        }
    for p in pits or []:
        num = p.team.team_number if p.team else p.team_id
        entry = result.setdefault(num, {
            'team_number': num, 'nickname': p.team.nickname if p.team else None, 'match_count': 0,
            'auto_balls_avg': 0, 'teleop_balls_avg': 0, 'total_avg': 0, 'total_stdev': 0,
            'max_total': 0, 'accuracy_avg': 0, 'intake_avg': 0, 'auto_accuracy_pct': None,
            'climb_rate': 0, 'climb_points_avg': 0, 'auto_climb_rate': 0, 'bump_rate': 0,
            'trench_rate': 0, 'recent_total_avg': 0, 'matches': [], 'pit': None,
        })
        entry['pit'] = {
            'drivetrain': p.drivetrain_type, 'motors': p.motor_type, 'motor_count': p.motor_count,
            'weight': p.weight, 'climb_level': p.climb_level, 'intake': p.intake_type,
            'scoring': p.scoring_preference, 'photo_path': p.photo_path or '',
        }
    for entry in result.values():
        entry['power_score'] = power_score(entry)
    return result


def power_score(s):
    """Simple, explainable pick-list score (0 when no match data)."""
    if not s.get('match_count'):
        return 0
    return round(s['auto_balls_avg'] * 2.5 + s['teleop_balls_avg'] * 1.5 +
                 s['accuracy_avg'] * 2 + s['climb_points_avg'] * 4 -
                 s['total_stdev'] * 0.5, 2)


def stats_for(user, event_ids):
    """Per-team stats for the user's org over the given events."""
    if not event_ids:
        return {}
    q = match_query(user).filter(MatchScoutData.event_id.in_(event_ids)).order_by(MatchScoutData.match_number)
    pq = pit_query(user).filter(PitScoutData.event_id.in_(event_ids))
    return team_stats(q.all(), pq.all())


def scouter_counts(user, event_ids=None):
    """{user_id: (matches, pits)} for the user's team in one query each."""
    mq = db.session.query(MatchScoutData.scouter_id, func.count(MatchScoutData.id)).filter(
        MatchScoutData.org_team_id == user.team_id)
    pq = db.session.query(PitScoutData.scouter_id, func.count(PitScoutData.id)).filter(
        PitScoutData.org_team_id == user.team_id)
    if event_ids is not None:
        mq = mq.filter(MatchScoutData.event_id.in_(event_ids or [-1]))
        pq = pq.filter(PitScoutData.event_id.in_(event_ids or [-1]))
    matches = dict(mq.group_by(MatchScoutData.scouter_id).all())
    pits = dict(pq.group_by(PitScoutData.scouter_id).all())
    return matches, pits


def to_json(data):
    return json.dumps(data, default=str)
