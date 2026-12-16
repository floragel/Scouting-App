"""Shared business logic: data scoping, event resolution and statistics."""
import datetime
import json

from sqlalchemy import func

import frc_api
from models import (Event, MatchScoutData, PitScoutData, ScoutAssignment, Team, User, db)

SEASONS_BACK = 4


def seasons():
    """Selectable seasons, newest first. The next season shows up before its kickoff
    (as a preview) so teams can read about it and prepare their scouting form."""
    import seasons as season_info
    now = datetime.date.today().year
    top = max(now, frc_api.current_season() if frc_api.is_configured() else now)
    nxt = season_info.upcoming()
    if nxt and nxt['year'] == top + 1:
        top += 1
    return list(range(top, top - SEASONS_BACK - (1 if nxt else 0), -1))


def default_season():
    """Newest season that has started: a preview season is never the default."""
    import seasons as season_info
    all_ = seasons()
    nxt = season_info.upcoming()
    if nxt and all_[0] == nxt['year'] and len(all_) > 1:
        return all_[1]
    return all_[0]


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
    models = {}
    for m in matches:
        num = m.team.team_number if m.team else m.team_id
        s = out.setdefault(num, {
            'team_number': num,
            'nickname': m.team.nickname if m.team else None,
            'match_count': 0, 'auto_scored': [], 'auto_shot': [], 'teleop_shot': [],
            'accuracy': [], 'intake': [], 'climbs': 0, 'climb_pts': 0, 'auto_climbs': 0,
            'bump': 0, 'trench': 0, 'matches': [], 'pit': None, 'points': [],
        })
        s['match_count'] += 1
        s['points'].append(estimated_points(m, model_for_row(m, models)))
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
            'points': s['points'][-1],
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
            'points_avg': round(sum(s['points']) / n, 1),
            'points_stdev': round(_stdev(s['points']), 1),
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
            'trench_rate': 0, 'recent_total_avg': 0, 'points_avg': 0, 'points_stdev': 0, 'matches': [], 'pit': None,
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


# ─── Points model (2026 REBUILT) ──────────────────────────────────────────
# Used to turn a scouted row into estimated match points, for quality control
# and predictions. Season configs can override these values (see season_config).
DEFAULT_POINTS = {
    'fuel': 1,                       # each fuel scored in the active hub
    'auto_climb': 15,                # tower L1 during auto
    'endgame': {'L1': 10, 'L2': 20, 'L3': 30},
    # Teleop is scouted as "fuel shot" + a 1–5 accuracy rating: share that goes in.
    'accuracy': {1: 0.2, 2: 0.4, 3: 0.6, 4: 0.8, 5: 0.95},
}


def points_model(year=None, org_team_id=None):
    """Points values for a team's season (its own overrides from the form editor, if any)."""
    try:
        from season_config import points_for
        return points_for(year, org_team_id) or DEFAULT_POINTS
    except Exception:
        return DEFAULT_POINTS


def model_for_row(m, cache=None):
    """Points model matching a scouted row's team and season (memoised in `cache`)."""
    year = m.event.year if m.event else None
    key = (m.org_team_id, year)
    if cache is None:
        return points_model(year, m.org_team_id)
    if key not in cache:
        cache[key] = points_model(year, m.org_team_id)
    return cache[key]


def estimated_points(m, model=None):
    """Estimated points one robot contributed in one scouted match."""
    model = model or DEFAULT_POINTS
    acc = model['accuracy'].get(int(m.teleop_shooter_accuracy or 3), 0.6) if m.teleop_shooter_accuracy else 0.6
    pts = (m.auto_balls_scored or 0) * model['fuel']
    pts += (m.teleop_balls_shot or 0) * acc * model['fuel']
    if _climbed(m.auto_climb):
        pts += model['auto_climb']
    pts += model['endgame'].get(str(m.endgame_climb or 'None'), 0)
    if model.get('custom') and m.extra_json:
        try:
            extra = json.loads(m.extra_json)
        except ValueError:
            extra = {}
        for fid, ftype, value in model['custom']:
            v = extra.get(fid)
            if ftype == 'counter' and isinstance(v, (int, float)):
                pts += v * value
            elif ftype == 'toggle' and v is True:
                pts += value
    return round(pts, 1)


def quality_report(user, event):
    """Compare what our scouts recorded with the official alliance scores from TBA.

    An alliance is "checkable" when all three robots were scouted. Official scores
    include fouls and things we don't scout, so we also report the event-wide bias
    and flag alliances whose gap is far from it.
    """
    model = points_model(event.year, user.team_id)
    rows = match_query(user).filter(MatchScoutData.event_id == event.id).all()
    by_slot = {}
    for r in rows:
        if r.match_key and r.team:
            by_slot[(r.match_key, r.team.team_number)] = r

    alliances = []
    for m in frc_api.sorted_matches(frc_api.get_event_matches(event.tba_key)):
        for color in ('red', 'blue'):
            a = (m.get('alliances') or {}).get(color) or {}
            official = a.get('score')
            if official is None or official < 0:
                continue
            robots = []
            for k in a.get('team_keys', []):
                num = int(k[3:]) if k[3:].isdigit() else 0
                r = by_slot.get((m['key'], num))
                robots.append({'team': num, 'scouted': r is not None, 'row_id': r.id if r else None,
                               'points': estimated_points(r, model) if r else None,
                               'scouter_id': r.scouter_id if r else None,
                               'scouter': r.scouter.name if r and r.scouter else None})
            scouted = [x for x in robots if x['scouted']]
            est = round(sum(x['points'] for x in scouted), 1)
            alliances.append({'match_key': m['key'], 'label': frc_api.match_label(m), 'color': color,
                              'official': official, 'estimated': est, 'robots': robots,
                              'coverage': len(scouted), 'complete': len(scouted) == len(robots) and robots})

    complete = [a for a in alliances if a['complete']]
    ratios = sorted(a['estimated'] / a['official'] for a in complete if a['official'] > 0)
    bias = ratios[len(ratios) // 2] if ratios else 1.0          # median estimated/official
    for a in alliances:
        if not a['complete'] or a['official'] <= 0:
            a['error'] = None
            a['flag'] = 'missing' if a['coverage'] < len(a['robots']) else None
            continue
        expected = a['official'] * bias                          # official score in "our scouting units"
        a['error'] = round(a['estimated'] - expected, 1)
        a['error_pct'] = round(100 * a['error'] / expected, 1) if expected else 0
        a['flag'] = 'check' if abs(a['error']) > max(10, 0.25 * expected) else None

    # Per-scout accuracy: each checkable alliance's error is shared by the scouts who covered it.
    scouts = {}
    for a in alliances:
        if a.get('error') is None:
            continue
        for rb in a['robots']:
            s = scouts.setdefault(rb['scouter_id'], {'scouter_id': rb['scouter_id'], 'name': rb['scouter'],
                                                     'alliances': 0, 'abs_err': 0.0, 'err': 0.0, 'flags': 0})
            s['alliances'] += 1
            s['abs_err'] += abs(a['error_pct'])
            s['err'] += a['error_pct']
            s['flags'] += 1 if a['flag'] else 0
    scout_rows = []
    for s in scouts.values():
        n = s['alliances']
        scout_rows.append({**s, 'mean_abs_error_pct': round(s['abs_err'] / n, 1), 'bias_pct': round(s['err'] / n, 1)})
    scout_rows.sort(key=lambda s: s['mean_abs_error_pct'])

    errs = sorted(abs(a['error_pct']) for a in alliances if a.get('error') is not None)
    total_slots = sum(len(a['robots']) for a in alliances)
    return {
        'alliances': alliances,
        'scouts': scout_rows,
        'summary': {
            'played_alliances': len(alliances),
            'checkable': len(complete),
            'coverage_pct': round(100 * sum(a['coverage'] for a in alliances) / total_slots, 1) if total_slots else 0,
            'median_error_pct': errs[len(errs) // 2] if errs else None,
            'flagged': sum(1 for a in alliances if a['flag'] == 'check'),
            'missing': sum(1 for a in alliances if a['flag'] == 'missing'),
            'bias': round(bias, 3),
        },
    }


# ─── Match prediction ─────────────────────────────────────────────────────

def _phi(x):
    import math
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def predict_alliances(red, blue, stats, our_number=None):
    """Predict an alliance matchup from scouted points (mean + spread per robot).

    Teams without match data count as an average robot of the event with a wide spread.
    Returns predicted scores in official-score units when a bias is supplied by the caller.
    """
    played = [s for s in stats.values() if s.get('match_count')]
    avg_pts = sum(s['points_avg'] for s in played) / len(played) if played else 20.0
    avg_sd = sum(s['points_stdev'] for s in played) / len(played) if played else 10.0

    def side(teams):
        mean = var = 0.0
        robots = []
        for t in teams:
            st = stats.get(int(t))
            known = bool(st and st.get('match_count'))
            m = st['points_avg'] if known else avg_pts
            sd = (st['points_stdev'] or avg_sd * 0.8) if known and st['match_count'] > 1 else avg_sd * 1.5
            if known and st['match_count'] < 3:   # few matches: pull towards the event average
                w = st['match_count'] / 3
                m = w * m + (1 - w) * avg_pts
            mean += m
            var += sd ** 2
            robots.append({'team': int(t), 'expected': round(m, 1), 'known': known,
                           'matches': st['match_count'] if st else 0, 'is_us': our_number == int(t)})
        return mean, var, robots

    rm, rv, rr = side(red)
    bm, bv, br = side(blue)
    p_red = _phi((rm - bm) / max(1.0, (rv + bv) ** 0.5))
    unknown = sum(1 for r in rr + br if not r['known'])
    return {
        'red': {'expected': round(rm, 1), 'spread': round(rv ** 0.5, 1), 'robots': rr},
        'blue': {'expected': round(bm, 1), 'spread': round(bv ** 0.5, 1), 'robots': br},
        'p_red': round(p_red, 3),
        'confidence': 'low' if unknown >= 3 else 'medium' if unknown else 'high',
    }


def event_predictions(user, event):
    """Predictions for every match of the event, plus how well the model did on played ones.

    Played matches are predicted only with data scouted *before* them, so the accuracy
    shown is what the model would really have achieved.
    """
    matches = frc_api.sorted_matches(frc_api.get_event_matches(event.tba_key))
    order = {m['key']: i for i, m in enumerate(matches)}
    rows = match_query(user).filter(MatchScoutData.event_id == event.id).all()
    pits = pit_query(user).filter(PitScoutData.event_id == event.id).all()
    full = team_stats(rows, pits)
    us = user.team.team_number if user.team else None
    out, right, checked = [], 0, 0
    for idx, m in enumerate(matches):
        al = m.get('alliances') or {}
        red = [k[3:] for k in (al.get('red') or {}).get('team_keys', [])]
        blue = [k[3:] for k in (al.get('blue') or {}).get('team_keys', [])]
        if len(red) != 3 or len(blue) != 3:
            continue
        rs, bs = (al.get('red') or {}).get('score', -1), (al.get('blue') or {}).get('score', -1)
        played = rs is not None and rs >= 0 and bs is not None and bs >= 0
        if played:
            prior = [r for r in rows if order.get(r.match_key, 10 ** 6) < idx]
            p = predict_alliances(red, blue, team_stats(prior), us)
        else:
            p = predict_alliances(red, blue, full, us)
        entry = {'key': m['key'], 'label': frc_api.match_label(m), 'time': m.get('predicted_time') or m.get('time'),
                 'red': red, 'blue': blue, 'prediction': p, 'played': played}
        if played:
            entry['score'] = {'red': rs, 'blue': bs}
            if rs != bs and p['confidence'] != 'low':
                checked += 1
                right += 1 if (p['p_red'] >= 0.5) == (rs > bs) else 0
        out.append(entry)
    return {'matches': out, 'accuracy': {'correct': right, 'checked': checked,
                                         'pct': round(100 * right / checked) if checked else None}}


# ─── Scout leaderboard ────────────────────────────────────────────────────

BADGES = [
    # (id, icon, label, description, test(stats))
    ('first', 'flag', 'First report', 'Submitted a first report', lambda s: s['matches'] + s['pits'] >= 1),
    ('m25', 'visibility', '25 matches', 'Scouted 25 matches', lambda s: s['matches'] >= 25),
    ('m100', 'military_tech', '100 matches', 'Scouted 100 matches', lambda s: s['matches'] >= 100),
    ('pit', 'build', 'Pit crew', 'Wrote 10 pit reports', lambda s: s['pits'] >= 10),
    ('sharp', 'target', 'Sharp eye', 'Within 12% of official scores over 10+ alliances',
     lambda s: s['checked'] >= 10 and s['error'] is not None and s['error'] <= 12),
    ('notes', 'edit_note', 'Storyteller', 'Left useful notes on 20 reports', lambda s: s['with_notes'] >= 20),
    ('paths', 'gesture', 'Path artist', 'Drew 10 autonomous paths', lambda s: s['paths'] >= 10),
]


def scout_leaderboard(user, year, event=None):
    """Points: 10 per match report, 15 per pit report, up to +50% for accuracy."""
    events = [event] if event else [e for e in events_for_year(year)]
    event_ids = [e.id for e in events]
    members = User.query.filter_by(team_id=user.team_id, status='active').all()
    s = {m.id: {'id': m.id, 'name': m.name, 'picture': m.profile_picture, 'initials': m.initials,
                'matches': 0, 'pits': 0, 'with_notes': 0, 'paths': 0, 'checked': 0, 'abs_err': 0.0,
                'error': None, 'last': None} for m in members}
    if event_ids:
        for r in match_query(user).filter(MatchScoutData.event_id.in_(event_ids)).all():
            e = s.get(r.scouter_id)
            if not e:
                continue
            e['matches'] += 1
            e['with_notes'] += 1 if r.notes and len(r.notes.strip()) >= 15 else 0
            e['paths'] += 1 if r.auto_trajectory and r.auto_trajectory not in ('[]', 'null') else 0
            ts = r.updated_at or r.created_at
            if ts and (e['last'] is None or ts > e['last']):
                e['last'] = ts
        for p in pit_query(user).filter(PitScoutData.event_id.in_(event_ids)).all():
            if p.scouter_id in s:
                s[p.scouter_id]['pits'] += 1
        for ev in events:
            if not ev.tba_key or ev.status == 'upcoming':
                continue
            try:
                q = quality_report(user, ev)
            except Exception:
                continue
            for sc in q['scouts']:
                if sc['scouter_id'] in s:
                    s[sc['scouter_id']]['checked'] += sc['alliances']
                    s[sc['scouter_id']]['abs_err'] += sc['mean_abs_error_pct'] * sc['alliances']
    rows = []
    for e in s.values():
        if e['checked']:
            e['error'] = round(e['abs_err'] / e['checked'], 1)
        base = e['matches'] * 10 + e['pits'] * 15
        accuracy_bonus = 0
        if e['error'] is not None and e['checked'] >= 5:
            accuracy_bonus = round(base * max(0.0, 0.5 - e['error'] / 60))   # 0% gap → +50%, 30%+ → 0
        e['points'] = base + accuracy_bonus
        e['accuracy_bonus'] = accuracy_bonus
        e['badges'] = [{'id': b[0], 'icon': b[1], 'label': b[2], 'description': b[3]} for b in BADGES if b[4](e)]
        e['last'] = e['last'].isoformat() if e['last'] else None
        e.pop('abs_err')
        rows.append(e)
    rows.sort(key=lambda e: (-e['points'], e['name'] or ''))
    for i, e in enumerate(rows, 1):
        e['rank'] = i
    return rows
