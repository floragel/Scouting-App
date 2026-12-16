"""Fill a LOCAL development database with a realistic demo event.

    cd backend && flask --app app.py db upgrade && cd .. && python scripts/dev_seed.py

Creates team 6622 with an admin and scouts, a fake event "2026demo" with 24
teams, a qualification schedule (half played), match + pit scouting data and
a fake TBA cache so schedule features work without a TBA API key.

Dev-only credentials (local database only, never use in production):
    admin@example.test / dev-password-6622
    scout1@example.test … scout6@example.test / dev-password-6622
"""
import datetime
import json
import os
import random
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'backend'))
if os.environ.get('DATABASE_URL', '').startswith('postgres'):
    sys.exit('Refusing to seed a PostgreSQL (production?) database.')

from werkzeug.security import generate_password_hash  # noqa: E402

from app import app  # noqa: E402
from models import (Event, MatchScoutData, PitScoutData, ScoutAssignment, TbaCache, Team, User, db)  # noqa: E402

DEV_PASSWORD = 'dev-password-6622'
EVENT_KEY = '2026demo'
NICKS = ['StanRobotix', 'The Cheesy Poofs', 'Robonauts', 'Simbotics', 'Thunder Chickens', 'Ultraviolet',
         'Spartans', 'Dragons', 'Iron Lions', 'Mechadroids', 'Gearheads', 'Voltage', 'Patriots', 'Bobcats',
         'CyberCats', 'Nuts & Bolts', 'Overclocked', 'Sparky', 'Titanium Tigers', 'RoboRavens',
         'Quantum Leap', 'Polar Bots', 'Wired Wizards', 'Blue Comets']
NUMBERS = [6622, 254, 118, 1114, 33, 2056, 1678, 5254, 3683, 4476, 6329, 7563, 3990, 5895, 2626, 4253,
           6540, 7700, 8089, 5024, 6948, 3117, 2852, 4920]

random.seed(6622)


def _start(num, color):
    # Each team has a favourite spot (+ jitter); blue starts on the other side of the field.
    rnd = random.Random(num)
    x, y = rnd.uniform(.12, .28), rnd.choice([.25, .5, .75])
    x, y = x + random.uniform(-.02, .02), y + random.uniform(-.05, .05)
    return {'x': round(1 - x if color == 'blue' else x, 3), 'y': round(1 - y if color == 'blue' else y, 3)}


def _path(start, skill):
    if random.random() > skill + .2:
        return []
    side = -1 if start['x'] > .5 else 1
    pts, x, y = [], start['x'], start['y']
    tx, ty = start['x'] + side * random.uniform(.12, .25), random.choice([.3, .5, .7])
    for i in range(12):
        f = (i + 1) / 12
        pts.append({'x': round(x + (tx - x) * f, 3), 'y': round(y + (ty - y) * f + random.uniform(-.01, .01), 3)})
    return [{'color': '#F2C230', 'points': pts}]


def main():
    with app.app_context():
        if Team.query.filter_by(team_number=6622).first() and User.query.filter_by(email='admin@example.test').first():
            print('Already seeded.')
            return
        pw = generate_password_hash(DEV_PASSWORD)
        teams = {}
        for num, nick in zip(NUMBERS, NICKS):
            t = Team.query.filter_by(team_number=num).first() or Team(team_number=num, tba_key=f'frc{num}', team_name=nick)
            t.nickname = nick
            t.city, t.state_prov, t.country = random.choice([('Montréal', 'QC', 'Canada'), ('Laval', 'QC', 'Canada'), ('Ottawa', 'ON', 'Canada'), ('Boston', 'MA', 'USA')])
            db.session.add(t)
            teams[num] = t
        db.session.flush()
        org = teams[6622]
        org.access_code = 'DEMO6622'
        org.active_event_key = EVENT_KEY

        today = datetime.date.today()
        ev = Event(tba_key=EVENT_KEY, name='Demo Regional (local)', location='Montréal, QC, Canada',
                   date=(today - datetime.timedelta(days=1)).isoformat(), end_date=(today + datetime.timedelta(days=1)).isoformat(),
                   year=2026, status='ongoing')
        db.session.add(ev)
        ev.teams = list(teams.values())

        admin = User(email='admin@example.test', name='Alex Admin', password_hash=pw, role='Admin, Head Scout',
                     status='active', team=org, join_date='2025-09-01')
        db.session.add(admin)
        scouts = []
        names = ['Jisoo Park', 'Saulius K.', 'Danaé R.', 'Malik B.', 'Chloé T.', 'Noah L.']
        roles = ['Stand Scout', 'Stand Scout', 'Stand Scout, Pit Scout', 'Pit Scout', 'Stand Scout', 'Drive Team']
        for i, (n, r) in enumerate(zip(names, roles), 1):
            s = User(email=f'scout{i}@example.test', name=n, password_hash=pw, role=r, status='active',
                     team=org, join_date='2025-09-15')
            db.session.add(s)
            scouts.append(s)
        db.session.add(User(email='newbie@example.test', name='Pending Pat', password_hash=pw, role='Stand Scout',
                            status='pending', team=org))
        db.session.flush()
        scouts[0].partner_id, scouts[1].partner_id = scouts[1].id, scouts[0].id

        # Schedule: 30 quals, first 16 played
        start = int(time.time()) - 16 * 420
        matches = []
        for q in range(1, 31):
            picks = random.sample(NUMBERS, 6)
            if q in (3, 9, 17, 22, 28) and 6622 not in picks:
                picks[random.randrange(6)] = 6622
            t = start + (q - 1) * 420
            played = q <= 16
            matches.append({
                'key': f'{EVENT_KEY}_qm{q}', 'comp_level': 'qm', 'set_number': 1, 'match_number': q,
                'event_key': EVENT_KEY, 'time': t, 'predicted_time': t, 'actual_time': t if played else None,
                'alliances': {
                    'red': {'team_keys': [f'frc{n}' for n in picks[:3]], 'score': random.randint(40, 140) if played else -1},
                    'blue': {'team_keys': [f'frc{n}' for n in picks[3:]], 'score': random.randint(40, 140) if played else -1},
                },
                'winning_alliance': '',
            })

        skill = {n: random.uniform(0.2, 1.0) for n in NUMBERS}
        skill[254] = skill[1678] = 0.97
        import services  # noqa: E402  (points model, to make official scores consistent)
        for qi, m in enumerate(matches[:16]):
            for color in ('red', 'blue'):
                alliance_pts = 0.0
                for k in m['alliances'][color]['team_keys']:
                    num = int(k[3:])
                    if num == 6622:
                        alliance_pts += random.uniform(15, 40)  # our robot, never scouted by us
                        continue
                    s = skill[num]
                    shot_a = random.randint(0, 6)
                    db.session.add(MatchScoutData(
                        org_team_id=org.id, team_id=teams[num].id, event_id=ev.id, match_key=m['key'], comp_level='qm',
                        match_number=m['match_number'], auto_start_balls=random.randint(0, 3), auto_balls_shot=shot_a,
                        auto_balls_scored=int(shot_a * s), auto_climb='L1' if random.random() < s * .3 else 'None',
                        teleop_intake_speed=max(1, min(5, round(s * 5 + random.uniform(-1, 1)))),
                        teleop_shooter_accuracy=max(1, min(5, round(s * 5 + random.uniform(-1, 1)))),
                        teleop_balls_shot=int(s * 16 + random.uniform(-3, 3)) if s * 16 > 3 else random.randint(0, 4),
                        passes_bump=random.random() < s, passes_trench=random.random() < s * .7,
                        endgame_climb=random.choices(['None', 'L1', 'L2', 'L3'], [1 - s, .3, s * .6, s * .5])[0],
                        notes=random.choice(['', '', 'Fast cycles', 'Defended well', 'Tipped once', 'Intake jammed in teleop', 'Great driver']),
                        starting_position=json.dumps(start := _start(num, color)),
                        auto_trajectory=json.dumps(_path(start, s)),
                        scouter_id=random.choice(scouts[:5]).id))
                    db.session.flush()
                    alliance_pts += services.estimated_points(MatchScoutData.query.order_by(MatchScoutData.id.desc()).first())
                # Official score = what robots did * fouls/bonus factor + noise; a few deliberate scouting mistakes.
                off = alliance_pts * 1.12 + random.uniform(-6, 6)
                if (qi, color) in ((4, 'red'), (11, 'blue')):
                    off *= 1.7
                m['alliances'][color]['score'] = max(0, round(off))
        for num in NUMBERS[1:16]:
            db.session.add(PitScoutData(
                org_team_id=org.id, team_id=teams[num].id, event_id=ev.id,
                drivetrain_type=random.choice(['Swerve', 'Swerve', 'Tank', 'Mecanum']),
                motor_type=random.choice(['Kraken X60', 'NEO Vortex', 'Falcon 500']), motor_count=random.choice([4, 8]),
                weight=round(random.uniform(95, 125), 1), dimensions_l=28, dimensions_w=random.choice([26, 28, 30]),
                max_fuel_capacity=random.randint(10, 60), climb_level=random.choice(['None', 'L1', 'L2', 'L3']),
                scoring_preference=random.choice(['High', 'Low', 'Both']), intake_type=random.choice(['Ground', 'Chute', 'Both']),
                auto_leave=True, auto_score_fuel=random.random() < .7, notes='Friendly team, good build quality',
                scouter_id=scouts[3].id))

        # Pending assignments for upcoming matches
        for m in matches[16:20]:
            for i, k in enumerate(m['alliances']['red']['team_keys'] + m['alliances']['blue']['team_keys']):
                if k == 'frc6622':
                    continue
                db.session.add(ScoutAssignment(user_id=(admin if i == 0 else scouts[i % 5]).id, match_key=m['key'],
                                               team_key=k, event_key=EVENT_KEY, alliance_color='Red' if i < 3 else 'Blue'))
        for num in NUMBERS[16:20]:
            db.session.add(ScoutAssignment(user_id=admin.id, assignment_type='Pit', match_key='', team_key=f'frc{num}',
                                           event_key=EVENT_KEY))

        # Fake TBA cache (valid for 10 years) so the app works offline in dev
        far = datetime.datetime.utcnow() + datetime.timedelta(days=3650)
        simple_event = {'key': EVENT_KEY, 'name': ev.name, 'city': 'Montréal', 'state_prov': 'QC', 'country': 'Canada',
                        'start_date': ev.date, 'end_date': ev.end_date, 'year': 2026, 'event_type': 0}
        rankings = sorted(NUMBERS, key=lambda n: -skill[n])
        cache = {
            '/status': {'current_season': 2026, 'max_season': 2026},
            f'/event/{EVENT_KEY}/simple': simple_event,
            f'/event/{EVENT_KEY}/matches/simple': matches,
            f'/event/{EVENT_KEY}/teams/simple': [{'key': f'frc{n}', 'team_number': n, 'nickname': teams[n].nickname,
                                                   'name': teams[n].team_name, 'city': teams[n].city,
                                                   'state_prov': teams[n].state_prov, 'country': teams[n].country} for n in NUMBERS],
            f'/event/{EVENT_KEY}/rankings': {'rankings': [{'rank': i + 1, 'team_key': f'frc{n}', 'record': {'wins': random.randint(2, 6), 'losses': random.randint(0, 4), 'ties': 0}} for i, n in enumerate(rankings)]},
            '/team/frc6622/events/2026/simple': [simple_event],
            '/events/2026/simple': [simple_event],
        }
        for path, payload in cache.items():
            db.session.merge(TbaCache(path=path, payload=json.dumps(payload), fetched_at=far))
        db.session.commit()
        print(f'Seeded. Sign in with admin@example.test / {DEV_PASSWORD}')


if __name__ == '__main__':
    main()
