"""Server-rendered pages."""
from flask import Blueprint, abort, redirect, render_template, request, url_for

import frc_api
import season_config
import services
from models import Event, ScoutAssignment, Team, User, db, utcnow
from security import admin_required, current_user, login_required, member_required

pages_bp = Blueprint('pages', __name__)


def _year():
    seasons = services.seasons()
    year = request.args.get('year', type=int)
    return (year if year in seasons else services.default_season()), seasons


def _safe_next(target):
    if target and target.startswith('/') and not target.startswith('//') and '\\' not in target:
        return target
    return None


# ─── Public ───────────────────────────────────────────────────────────────

@pages_bp.route('/')
def index():
    user = current_user()
    if user is None:
        return redirect(url_for('pages.login_view'))
    return redirect(url_for('pages.dashboard_view' if user.is_active_member else 'pages.onboarding_view'))


@pages_bp.route('/login')
@pages_bp.route('/register', endpoint='register_view')
@pages_bp.route('/reset-password', endpoint='reset_password_view')
def login_view():
    user = current_user()
    if user is not None and request.path != '/reset-password':
        return redirect(_safe_next(request.args.get('next')) or url_for('pages.index'))
    mode = {'/register': 'register', '/reset-password': 'reset'}.get(request.path, 'login')
    return render_template('login.html', mode=mode, next=_safe_next(request.args.get('next')) or '')


# ─── Member pages ─────────────────────────────────────────────────────────

@pages_bp.route('/onboarding')
@login_required
def onboarding_view():
    user = current_user()
    if user.is_active_member:
        return redirect(url_for('pages.dashboard_view'))
    return render_template('onboarding.html')


@pages_bp.route('/dashboard')
@pages_bp.route('/scout-dashboard', endpoint='dashboard_legacy')
@member_required
def dashboard_view():
    user = current_user()
    year, seasons = _year()
    event = services.active_event(user, year)
    event_ids = [e.id for e in services.events_for_year(year)]

    matches_by_me, pits_by_me = services.scouter_counts(user, event_ids)
    my_matches = matches_by_me.get(user.id, 0)
    my_pits = pits_by_me.get(user.id, 0)

    pending = ScoutAssignment.query.filter_by(user_id=user.id, status='Pending').order_by(ScoutAssignment.id).all()

    schedule, our_next, coverage = [], None, None
    if event and event.tba_key:
        matches = frc_api.sorted_matches(frc_api.get_event_matches(event.tba_key))
        order = {m['key']: i for i, m in enumerate(matches)}
        pending.sort(key=lambda a: (a.assignment_type != 'Match', order.get(a.match_key, 10 ** 6), a.id))
        mine = frc_api.team_matches(matches, user.team.key)
        upcoming = [m for m in mine if not m.get('actual_time')]
        if upcoming:
            m = upcoming[0]
            our_next = {
                'label': frc_api.match_label(m), 'time': m.get('time') or m.get('predicted_time'),
                'alliance': 'red' if user.team.key in m['alliances']['red']['team_keys'] else 'blue',
                'red': [k[3:] for k in m['alliances']['red']['team_keys']],
                'blue': [k[3:] for k in m['alliances']['blue']['team_keys']],
                'key': m['key'].split('_', 1)[1],
            }
            pred = services.predict_alliances(our_next['red'], our_next['blue'],
                                              services.stats_for(user, [event.id]), user.team.team_number)
            p_red = pred['p_red']
            our_next['win_pct'] = round(100 * (p_red if our_next['alliance'] == 'red' else 1 - p_red))
            our_next['confidence'] = pred['confidence']
        schedule = [{
            'key': m['key'], 'label': frc_api.match_label(m), 'time': m.get('time'),
            'played': bool(m.get('actual_time')),
            'red': [k[3:] for k in m['alliances']['red']['team_keys']],
            'blue': [k[3:] for k in m['alliances']['blue']['team_keys']],
            'red_score': m['alliances']['red'].get('score'), 'blue_score': m['alliances']['blue'].get('score'),
            'ours': user.team.key in m['alliances']['red']['team_keys'] + m['alliances']['blue']['team_keys'],
        } for m in matches if m.get('comp_level') == 'qm']
        played = [m for m in matches if m.get('actual_time') and m.get('comp_level') == 'qm']
        if played:
            scouted = {(r.match_key, r.team_id) for r in services.match_query(user).filter_by(event_id=event.id).all()}
            played_keys = {p['key'] for p in played}
            done = sum(1 for (k, _) in scouted if k in played_keys)
            coverage = min(100, round(100 * done / (6 * len(played))))

    team_members = User.query.filter_by(team_id=user.team_id, status='active').all()
    active_cut = utcnow().timestamp() - 600
    active_now = sum(1 for m in team_members if m.last_active and m.last_active.timestamp() >= active_cut)

    import seasons as season_info
    upcoming = season_info.upcoming()
    return render_template('dashboard.html', seasons=seasons, selected_year=year, event=event, upcoming=upcoming,
                           assignments=pending, our_next=our_next, schedule=schedule, coverage=coverage,
                           my_matches=my_matches, my_pits=my_pits, active_now=active_now,
                           member_count=len(team_members))


@pages_bp.route('/events')
@member_required
def events_view():
    year, seasons = _year()
    return render_template('events.html', seasons=seasons, selected_year=year)


@pages_bp.route('/teams-dir')
@pages_bp.route('/teams', endpoint='teams_legacy')
@member_required
def teams_view():
    user = current_user()
    year, seasons = _year()
    events = services.events_for_year(year)
    active = services.active_event(user, year)
    if active and active not in events:
        events.insert(0, active)
    return render_template('teams.html', seasons=seasons, selected_year=year, events=events,
                           default_event_id=active.id if active else (events[0].id if events else None),
                           select_team=request.args.get('team', type=int))


@pages_bp.route('/rankings')
@member_required
def rankings_view():
    user = current_user()
    year, seasons = _year()
    events = services.events_for_year(year)
    event_ids = [e.id for e in events]
    selected_event = request.args.get('event', 'all')
    if selected_event != 'all' and selected_event.isdigit() and int(selected_event) in event_ids:
        event_ids = [int(selected_event)]
    stats = services.stats_for(user, event_ids)
    rows = []
    for s in stats.values():
        s = dict(s)
        s.pop('matches', None)
        rows.append(s)
    return render_template('rankings.html', seasons=seasons, selected_year=year, events=events,
                           selected_event=selected_event, rows=rows)


@pages_bp.route('/analytics')
@pages_bp.route('/head-scout-stats', endpoint='analytics_legacy')
@pages_bp.route('/head-scout-analytics', endpoint='analytics_legacy2')
@member_required
def analytics_view():
    user = current_user()
    year, seasons = _year()
    events = services.events_for_year(year)
    event_ids = [e.id for e in events]
    selected_event = request.args.get('event', 'all')
    if selected_event != 'all' and selected_event.isdigit() and int(selected_event) in event_ids:
        event_ids = [int(selected_event)]
    stats = services.stats_for(user, event_ids)
    return render_template('analytics.html', seasons=seasons, selected_year=year, events=events,
                           selected_event=selected_event, stats=list(stats.values()))


@pages_bp.route('/scouts')
@member_required
def scouts_view():
    """Scout leaderboard for the season or the current event."""
    user = current_user()
    year, seasons = _year()
    scope = request.args.get('scope', 'season')
    event = services.active_event(user, year) if scope == 'event' else None
    rows = services.scout_leaderboard(user, year, event)
    return render_template('scouts.html', seasons=seasons, selected_year=year, rows=rows,
                           scope='event' if event else 'season', event=event,
                           badges=[{'id': b[0], 'icon': b[1], 'label': b[2], 'description': b[3]} for b in services.BADGES])


@pages_bp.route('/quality')
@admin_required
def quality_view():
    """Scouting quality: our estimates vs official alliance scores."""
    user = current_user()
    year, seasons = _year()
    events = [e for e in services.events_for_year(year) if e.tba_key]
    event = None
    ev_id = request.args.get('event', type=int)
    if ev_id:
        event = next((e for e in events if e.id == ev_id), None)
    event = event or services.active_event(user, year)
    report = services.quality_report(user, event) if event and event.tba_key else None
    return render_template('quality.html', seasons=seasons, selected_year=year, events=events,
                           event=event, report=report)


@pages_bp.route('/picklist')
@admin_required
def picklist_view():
    user = current_user()
    year, seasons = _year()
    event = services.active_event(user, year)
    event_ids = [e.id for e in services.events_for_year(year)]
    stats = services.stats_for(user, event_ids)
    attending = None
    if event:
        services.sync_event_teams(event)
        attending = {t.team_number for t in event.teams}
    rows = []
    for s in stats.values():
        if attending and s['team_number'] not in attending:
            continue
        s = dict(s)
        s.pop('matches', None)
        rows.append(s)
    # Teams at the event without data yet
    if event:
        have = {r['team_number'] for r in rows}
        for t in event.teams:
            if t.team_number not in have and t.team_number != user.team.team_number:
                rows.append({'team_number': t.team_number, 'nickname': t.nickname, 'match_count': 0,
                             'power_score': 0, 'auto_balls_avg': 0, 'teleop_balls_avg': 0, 'accuracy_avg': 0,
                             'climb_rate': 0, 'total_avg': 0, 'total_stdev': 0, 'pit': None})
    rows = [r for r in rows if r['team_number'] != user.team.team_number]
    rows.sort(key=lambda r: r['power_score'], reverse=True)
    return render_template('picklist.html', seasons=seasons, selected_year=year, event=event, rows=rows)


@pages_bp.route('/drive-team-briefing')
@member_required
def briefing_view():
    user = current_user()
    year, seasons = _year()
    events = services.events_for_year(year)
    active = services.active_event(user, year)
    if active and active not in events:
        events.insert(0, active)
    return render_template('briefing.html', seasons=seasons, selected_year=year, events=events,
                           default_event_id=active.id if active else None,
                           preselect_match=request.args.get('match', ''))


@pages_bp.route('/members')
@member_required
def members_view():
    user = current_user()
    year, seasons = _year()
    event_ids = [e.id for e in services.events_for_year(year)]
    matches, pits = services.scouter_counts(user, event_ids)
    members = User.query.filter_by(team_id=user.team_id, status='active').order_by(User.name).all()
    data = []
    for m in members:
        d = m.to_public_dict()
        d['matches_scouted'] = matches.get(m.id, 0)
        d['pit_scouted'] = pits.get(m.id, 0)
        data.append(d)
    data.sort(key=lambda d: (-(d['matches_scouted'] + d['pit_scouted']), d['name'].lower()))
    return render_template('members.html', seasons=seasons, selected_year=year, members=data)


@pages_bp.route('/admin-hub')
@admin_required
def admin_hub_view():
    user = current_user()
    year, seasons = _year()
    members = User.query.filter_by(team_id=user.team_id).order_by(User.status.desc(), User.name).all()
    event_ids = [e.id for e in services.events_for_year(year)]
    matches, pits = services.scouter_counts(user, event_ids)
    member_dicts = []
    for m in members:
        d = m.to_dict(include_private=True)
        d['matches_scouted'] = matches.get(m.id, 0)
        d['pit_scouted'] = pits.get(m.id, 0)
        member_dicts.append(d)
    event = services.active_event(user, year)
    return render_template('admin.html', seasons=seasons, selected_year=year, members=member_dicts,
                           event=event, team=user.team)


@pages_bp.route('/profile')
@login_required
def profile_view():
    user = current_user()
    matches, pits = services.scouter_counts(user) if user.team_id else ({}, {})
    return render_template('profile.html', matches_scouted=matches.get(user.id, 0),
                           pit_scouted=pits.get(user.id, 0))


@pages_bp.route('/profile/edit')
@pages_bp.route('/profile-edit', endpoint='profile_edit_legacy')
@login_required
def profile_edit_view():
    return redirect(url_for('pages.profile_view'))


# ─── Scouting forms ───────────────────────────────────────────────────────

def _own_assignment(assignment_id, kind):
    user = current_user()
    a = db.session.get(ScoutAssignment, assignment_id)
    if a is None or a.assignment_type != kind:
        abort(404, description='This assignment does not exist or was already completed.')
    owner = db.session.get(User, a.user_id)
    if a.user_id != user.id and not (user.is_admin and owner and owner.team_id == user.team_id):
        abort(403, description='This assignment belongs to another scout.')
    return a


def _form(kind, key=None):
    """The team's form for the season of this event / match key (default season otherwise)."""
    year = services.event_year(key.split('_')[0]) if key else None
    return season_config.get_config(current_user().team_id, year or services.default_season(), kind)


@pages_bp.route('/season')
@login_required
def season_view():
    import i18n
    import seasons as season_info
    year, seasons = _year()
    lang = i18n.current_lang()
    info = season_info.get(year, lang)
    return render_template('season.html', seasons=seasons, selected_year=year, info=info,
                           known=season_info.known_years(), upcoming=season_info.upcoming())


@pages_bp.route('/season-form')
@admin_required
def season_form_view():
    year, seasons = _year()
    return render_template('season_form.html', seasons=seasons, selected_year=year,
                           types=season_config.FIELD_TYPES, phases=season_config.PHASES)


@pages_bp.route('/match-scout/<int:assignment_id>')
@member_required
def match_scout(assignment_id):
    a = _own_assignment(assignment_id, 'Match')
    team = Team.query.filter_by(tba_key=a.team_key).first()
    return render_template('match_scout.html', match_key=a.match_key, team_key=a.team_key,
                           alliance=(a.alliance_color or '').lower(), assignment_id=a.id,
                           team_name=team.display_name if team else '', match_label=a.match_label,
                           form=_form('match', a.event_key or a.match_key))


@pages_bp.route('/match-scout/new')
@member_required
def match_scout_manual():
    """Scout a match without an assignment (pick event / match / team on the page)."""
    user = current_user()
    event = services.active_event(user)
    return render_template('match_scout.html', match_key='', team_key='', alliance='', assignment_id='',
                           team_name='', match_label='', manual=True,
                           event_key=event.tba_key if event else '',
                           form=_form('match', event.tba_key if event else None))


@pages_bp.route('/pit-scout/<int:assignment_id>')
@member_required
def pit_scout(assignment_id):
    a = _own_assignment(assignment_id, 'Pit')
    team = Team.query.filter_by(tba_key=a.team_key).first()
    existing = None
    if team:
        event = services.ensure_event(a.event_key) if a.event_key else services.active_event(current_user())
        if event:
            existing = services.pit_query(current_user()).filter_by(team_id=team.id, event_id=event.id).first()
    return render_template('pit_scout.html', assignment_id=a.id, team_key=a.team_key, team=team,
                           existing=existing.to_dict() if existing else None,
                           existing_extra=season_config.answers_of(existing) if existing else {},
                           form=_form('pit', a.event_key))


@pages_bp.route('/pit-scout/new')
@member_required
def pit_scout_manual():
    event = services.active_event(current_user())
    team_number = request.args.get('team', type=int)
    team = Team.query.filter_by(team_number=team_number).first() if team_number else None
    return render_template('pit_scout.html', assignment_id='', team_key=f'frc{team_number}' if team_number else '',
                           team=team, existing=None, existing_extra={}, manual=True,
                           form=_form('pit', event.tba_key if event else None))
