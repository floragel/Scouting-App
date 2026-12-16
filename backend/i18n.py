"""English / French interface.

The templates are written in English. For a French user every HTML page is translated
on the server before it is sent (text nodes and placeholder / title / aria-label / alt
attributes), and the browser translates what scripts render later with the same
dictionary (see ``window.t`` in app.js). Nothing is sent to an outside service.

Lookups are exact (after collapsing whitespace) so user data such as notes and team
names is left alone unless it is identical to an interface string. Text with numbers or
names in it is matched by the patterns in ``i18n_fr.PATTERNS`` ("Saved {0} by {1}").
Mark any element with ``translate="no"`` to keep its text as is.
"""
import hashlib
import html
import json
import re

from flask import request

from i18n_fr import FR, PATTERNS

LANGS = {'en': 'English', 'fr': 'Français'}
DEFAULT = 'en'
COOKIE = 'lang'

_WS = re.compile(r'\s+')


def _compile(pairs):
    out = []
    for en, fr in pairs:
        parts = re.split(r'\{(\d)\}', en)
        rx = ''.join(re.escape(p) if i % 2 == 0 else '(.+?)' for i, p in enumerate(parts))
        out.append((re.compile('^' + rx + '$', re.S), fr, en))
    return out


_PATTERNS = _compile(PATTERNS)


def translate(text, lang, _depth=0):
    """Translated text, or None when there is nothing to translate."""
    if lang != 'fr' or not text or _depth > 2:
        return None
    key = _WS.sub(' ', text).strip()
    if not key:
        return None
    hit = FR.get(key)
    if hit is not None:
        return hit
    for rx, fr, _ in _PATTERNS:
        m = rx.match(key)
        if m:
            groups = [translate(g, lang, _depth + 1) or g for g in m.groups()]
            return re.sub(r'\{(\d)\}', lambda x: groups[int(x.group(1))], fr)
    return None


def t(text, lang=None):
    """Translate for the current request's language (or `lang`), falling back to the text."""
    return translate(text, lang or current_lang()) or text


# ─── HTML post-processing ─────────────────────────────────────────────────

_TOKENS = re.compile(r'(<script\b.*?</script\s*>|<style\b.*?</style\s*>|<textarea\b.*?</textarea\s*>|<!--.*?-->|<[^>]+>)',
                     re.S | re.I)
_ATTR = re.compile(r'(\s(?:placeholder|title|aria-label|alt)=")([^"]*)(")')
_SKIP_NEXT = re.compile(r'class="[^"]*material-symbols|translate="no"', re.I)


def _text_node(raw, lang):
    if not raw.strip():
        return raw
    out = translate(html.unescape(raw), lang)
    if out is None:
        return raw
    lead = raw[:len(raw) - len(raw.lstrip())]
    trail = raw[len(raw.rstrip()):]
    return lead + html.escape(out, quote=False) + trail


def _attr(m, lang):
    out = translate(html.unescape(m.group(2)), lang)
    return m.group(0) if out is None else m.group(1) + html.escape(out, quote=True) + m.group(3)


def translate_html(doc, lang):
    if lang == DEFAULT:
        return doc
    parts = _TOKENS.split(doc)
    skip = False
    for i, part in enumerate(parts):
        if not part:
            continue
        if part[0] == '<' and (i % 2 == 1):
            low = part[:9].lower()
            if low.startswith(('<script', '<style', '<textarea', '<!--')):
                continue
            if '=' in part:
                parts[i] = _ATTR.sub(lambda m: _attr(m, lang), part)
            skip = part[1] != '/' and bool(_SKIP_NEXT.search(part))
        else:
            if not skip:
                parts[i] = _text_node(part, lang)
            skip = False
    return ''.join(parts)


# ─── Language choice ──────────────────────────────────────────────────────

def current_lang():
    try:
        from security import current_user
        user = current_user()
    except Exception:
        user = None
    if user is not None and getattr(user, 'language', None) in LANGS:
        return user.language
    try:
        c = request.cookies.get(COOKIE)
        if c in LANGS:
            return c
        best = request.accept_languages.best_match(list(LANGS))
        return best or DEFAULT
    except RuntimeError:  # outside a request
        return DEFAULT


def client_bundle(lang):
    """JavaScript that gives the browser the dictionary (only loaded for French)."""
    if lang == DEFAULT:
        return 'window.I18N=null;'
    data = {'lang': lang, 'd': FR, 'p': [[rx.pattern, fr] for rx, fr, _ in _PATTERNS]}
    return 'window.I18N=' + json.dumps(data, ensure_ascii=False, separators=(',', ':')) + ';'


BUNDLE_VERSION = hashlib.sha256(client_bundle('fr').encode()).hexdigest()[:10]
