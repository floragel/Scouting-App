"""Season-configurable scouting forms.

Each team can, per season, add its own fields to the match and pit forms, hide the
built-in 2026 fields (for a new game), and change how many points each action is
worth. Answers to custom fields are stored as JSON in ``extra_json`` on each row.
"""
import json
import re

from models import SeasonForm, db, utcnow

KINDS = ('match', 'pit')
FIELD_TYPES = ('counter', 'rating', 'toggle', 'choice', 'text')
PHASES = {'match': ('auto', 'teleop', 'endgame'), 'pit': ('robot', 'auto', 'strategy')}
MAX_FIELDS = 40

DEFAULT_POINTS = {
    'fuel': 1,
    'auto_climb': 15,
    'endgame': {'L1': 10, 'L2': 20, 'L3': 30},
    'accuracy': {1: 0.2, 2: 0.4, 3: 0.6, 4: 0.8, 5: 0.95},
}

_ID_RE = re.compile(r'[^a-z0-9_]+')


def _num(v, default, lo, hi, cast=float):
    try:
        return max(lo, min(hi, cast(v)))
    except (TypeError, ValueError):
        return default


def _slug(text):
    s = _ID_RE.sub('_', str(text or '').strip().lower()).strip('_')
    return s[:30] or 'field'


def sanitize(kind, cfg):
    """Return a clean config from untrusted input (unknown keys dropped, values clamped)."""
    if kind not in KINDS:
        raise ValueError('Unknown form kind')
    cfg = cfg if isinstance(cfg, dict) else {}
    phases = PHASES[kind]
    fields, seen = [], set()
    for raw in (cfg.get('fields') or [])[:MAX_FIELDS]:
        if not isinstance(raw, dict):
            continue
        label = str(raw.get('label') or '').strip()[:60]
        ftype = raw.get('type')
        if not label or ftype not in FIELD_TYPES:
            continue
        fid = _slug(raw.get('id') or label)
        base, n = fid, 2
        while fid in seen:
            fid, n = f'{base[:27]}_{n}', n + 1
        seen.add(fid)
        f = {'id': fid, 'label': label, 'type': ftype,
             'phase': raw.get('phase') if raw.get('phase') in phases else phases[0],
             'help': str(raw.get('help') or '').strip()[:100]}
        if ftype == 'counter':
            f['max'] = int(_num(raw.get('max'), 99, 1, 999, int))
        if ftype == 'choice':
            opts = []
            for o in raw.get('options') or []:
                o = str(o).strip()[:30]
                if o and o not in opts:
                    opts.append(o)
            if len(opts) < 2:
                continue  # a choice needs at least two options
            f['options'] = opts[:8]
        if kind == 'match' and ftype in ('counter', 'toggle'):
            f['points'] = _num(raw.get('points'), 0, -100, 100)
        fields.append(f)
    out = {'fields': fields, 'hide_builtin': bool(cfg.get('hide_builtin'))}
    if kind == 'match':
        p = cfg.get('points') if isinstance(cfg.get('points'), dict) else {}
        eg = p.get('endgame') if isinstance(p.get('endgame'), dict) else {}
        out['points'] = {
            'fuel': _num(p.get('fuel'), DEFAULT_POINTS['fuel'], 0, 100),
            'auto_climb': _num(p.get('auto_climb'), DEFAULT_POINTS['auto_climb'], 0, 100),
            'endgame': {lv: _num(eg.get(lv), DEFAULT_POINTS['endgame'][lv], 0, 100) for lv in ('L1', 'L2', 'L3')},
        }
    return out


def _row(org_team_id, year, kind):
    if not org_team_id or not year:
        return None
    return SeasonForm.query.filter_by(org_team_id=org_team_id, year=int(year), kind=kind).first()


def get_config(org_team_id, year, kind):
    row = _row(org_team_id, year, kind)
    try:
        raw = json.loads(row.config_json) if row else {}
    except ValueError:
        raw = {}
    return sanitize(kind, raw)


def save_config(user, year, kind, cfg):
    clean = sanitize(kind, cfg)
    row = _row(user.team_id, year, kind)
    if row is None:
        row = SeasonForm(org_team_id=user.team_id, year=int(year), kind=kind)
        db.session.add(row)
    row.config_json = json.dumps(clean)
    row.updated_by = user.id
    row.updated_at = utcnow()
    return clean


def parse_answers(fields, raw):
    """Validate the answers sent for the custom fields; unknown keys are dropped."""
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for f in fields:
        v = raw.get(f['id'])
        if v is None or v == '':
            continue
        t = f['type']
        if t == 'counter':
            out[f['id']] = int(_num(v, 0, 0, f.get('max', 999), int))
        elif t == 'rating':
            r = int(_num(v, 0, 0, 5, int))
            if r:
                out[f['id']] = r
        elif t == 'toggle':
            out[f['id']] = v is True or str(v).lower() in ('1', 'true', 'on', 'yes')
        elif t == 'choice':
            if str(v) in f.get('options', []):
                out[f['id']] = str(v)
        elif t == 'text':
            out[f['id']] = str(v).strip()[:500]
    return out


def answers_of(row):
    try:
        d = json.loads(row.extra_json or '{}')
        return d if isinstance(d, dict) else {}
    except (ValueError, TypeError):
        return {}


def points_for(year, org_team_id=None):
    """Points model for a team's season: defaults, its overrides, and custom field points."""
    if not org_team_id:
        return None
    cfg = get_config(org_team_id, year, 'match')
    p = cfg['points']
    return {'fuel': p['fuel'], 'auto_climb': p['auto_climb'], 'endgame': dict(p['endgame']),
            'accuracy': DEFAULT_POINTS['accuracy'],
            'custom': [(f['id'], f['type'], f['points']) for f in cfg['fields'] if f.get('points')]}


def custom_summary(fields, rows):
    """Per-field summary over a team's rows: average, % yes, most common choice."""
    out = []
    for f in fields:
        vals = [a[f['id']] for a in (answers_of(r) for r in rows) if f['id'] in a]
        if f['type'] == 'text':
            vals = [v for v in vals if v]
            value = vals[-1] if vals else None
        elif not vals:
            value = None
        elif f['type'] in ('counter', 'rating'):
            value = round(sum(vals) / len(vals), 2)
        elif f['type'] == 'toggle':
            value = round(100 * sum(1 for v in vals if v) / len(vals))
        else:  # choice
            value = max(set(vals), key=vals.count)
        out.append({'id': f['id'], 'label': f['label'], 'type': f['type'], 'phase': f['phase'],
                    'value': value, 'n': len(vals)})
    return out
