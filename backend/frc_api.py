"""The Blue Alliance (TBA) API client with caching.

* The API key comes ONLY from the ``TBA_API_KEY`` environment variable.
* Responses are cached in memory and in the ``tba_cache`` table, and refreshed
  with ``If-Modified-Since`` as TBA recommends, so pages stay fast and keep
  working (with slightly stale data) when TBA or the venue Wi-Fi is down.
"""
import datetime
import json
import logging
import os
import threading
import time

import requests

log = logging.getLogger(__name__)

BASE_URL = 'https://www.thebluealliance.com/api/v3'
STATBOTICS_URL = 'https://api.statbotics.io/v3'
TIMEOUT = 6

# TTLs (seconds)
TTL_MATCHES = 60
TTL_RANKINGS = 120
TTL_TEAMS = 6 * 3600
TTL_EVENTS = 12 * 3600
TTL_STATIC = 24 * 3600

_http = requests.Session()
_mem = {}
_mem_lock = threading.Lock()


def api_key():
    return os.environ.get('TBA_API_KEY', '').strip()


def is_configured():
    return bool(api_key())


def _mem_get(path):
    with _mem_lock:
        hit = _mem.get(path)
    if hit and hit[0] > time.time():
        return hit[1]
    return None


def _mem_put(path, data, ttl):
    with _mem_lock:
        if len(_mem) > 500:
            _mem.clear()
        _mem[path] = (time.time() + ttl, data)


def _db_cache_get(path):
    try:
        from models import TbaCache, db
        return db.session.get(TbaCache, path)
    except Exception:
        _safe_rollback()
        return None


def _db_cache_put(path, data, last_modified):
    try:
        from models import TbaCache, db, utcnow
        row = db.session.get(TbaCache, path)
        payload = json.dumps(data)
        if row is None:
            db.session.add(TbaCache(path=path, payload=payload, last_modified=last_modified, fetched_at=utcnow()))
        else:
            row.payload = payload
            row.last_modified = last_modified
            row.fetched_at = utcnow()
        db.session.commit()
    except Exception as e:
        log.debug('tba cache write failed: %s', e)
        _safe_rollback()


def _db_cache_touch(row):
    try:
        from models import db, utcnow
        row.fetched_at = utcnow()
        db.session.commit()
    except Exception:
        _safe_rollback()


def _safe_rollback():
    try:
        from models import db
        db.session.rollback()
    except Exception:
        pass


def tba_get(path, ttl=TTL_MATCHES, default=None):
    """GET ``path`` from TBA with memory + DB caching. Returns ``default`` on failure."""
    cached = _mem_get(path)
    if cached is not None:
        return cached

    row = _db_cache_get(path)
    stale = None
    if row is not None:
        try:
            stale = json.loads(row.payload)
        except ValueError:
            stale = None
        age = (datetime.datetime.utcnow() - row.fetched_at).total_seconds() if row.fetched_at else 1e9
        if stale is not None and age < ttl:
            _mem_put(path, stale, ttl - age)
            return stale

    key = api_key()
    if not key:
        log.warning('TBA_API_KEY is not set; returning cached/default data for %s', path)
        return stale if stale is not None else default

    headers = {'X-TBA-Auth-Key': key}
    if row is not None and row.last_modified and stale is not None:
        headers['If-Modified-Since'] = row.last_modified
    try:
        res = _http.get(BASE_URL + path, headers=headers, timeout=TIMEOUT)
    except requests.RequestException as e:
        log.warning('TBA request failed for %s: %s', path, e)
        return stale if stale is not None else default

    if res.status_code == 304 and stale is not None:
        _db_cache_touch(row)
        _mem_put(path, stale, ttl)
        return stale
    if res.status_code == 200:
        try:
            data = res.json()
        except ValueError:
            return stale if stale is not None else default
        _db_cache_put(path, data, res.headers.get('Last-Modified'))
        _mem_put(path, data, ttl)
        return data
    log.warning('TBA %s returned HTTP %s', path, res.status_code)
    return stale if stale is not None else default


# ─── Convenience wrappers ─────────────────────────────────────────────────

def get_status():
    return tba_get('/status', TTL_EVENTS, {}) or {}


def current_season():
    return get_status().get('current_season') or datetime.date.today().year


def get_events_for_year(year):
    return tba_get(f'/events/{int(year)}/simple', TTL_EVENTS, []) or []


def get_event(event_key):
    return tba_get(f'/event/{event_key}/simple', TTL_EVENTS, None)


def get_teams_for_event(event_key):
    return tba_get(f'/event/{event_key}/teams/simple', TTL_TEAMS, []) or []


def get_event_matches(event_key):
    return tba_get(f'/event/{event_key}/matches/simple', TTL_MATCHES, []) or []


def get_event_rankings(event_key):
    return tba_get(f'/event/{event_key}/rankings', TTL_RANKINGS, {}) or {}


def get_event_oprs(event_key):
    return tba_get(f'/event/{event_key}/oprs', TTL_RANKINGS, {}) or {}


def get_team_info(team_key):
    return tba_get(f'/team/{team_key}/simple', TTL_STATIC, {}) or {}


def get_team_events(team_key, year):
    return tba_get(f'/team/{team_key}/events/{int(year)}/simple', TTL_EVENTS, []) or []


def get_match(match_key):
    return tba_get(f'/match/{match_key}/simple', TTL_MATCHES, None)


def sorted_matches(matches):
    """Sort TBA matches in schedule order (quals, then playoffs, then by number)."""
    order = {'qm': 0, 'ef': 1, 'qf': 2, 'sf': 3, 'f': 4}
    return sorted(matches or [], key=lambda m: (
        order.get(m.get('comp_level'), 9), m.get('set_number') or 0, m.get('match_number') or 0))


def match_label(match):
    level = (match.get('comp_level') or 'qm')
    if level == 'qm':
        return f"Q{match.get('match_number')}"
    if level == 'f':
        return f"F{match.get('match_number')}"
    return f"{level.upper()}{match.get('set_number')}-{match.get('match_number')}"


def team_matches(matches, team_key):
    out = []
    for m in matches or []:
        red = m.get('alliances', {}).get('red', {}).get('team_keys', [])
        blue = m.get('alliances', {}).get('blue', {}).get('team_keys', [])
        if team_key in red or team_key in blue:
            out.append(m)
    return sorted_matches(out)


def statbotics_team_year(team_number, year):
    path = f'statbotics:/team_year/{int(team_number)}/{int(year)}'
    cached = _mem_get(path)
    if cached is not None:
        return cached
    try:
        res = _http.get(f'{STATBOTICS_URL}/team_year/{int(team_number)}/{int(year)}', timeout=TIMEOUT)
        if res.status_code == 200:
            data = res.json()
            _mem_put(path, data, TTL_RANKINGS * 5)
            return data
    except requests.RequestException:
        pass
    return None
