"""List interface text that is still English on French pages (dev database).

    venv/bin/python scripts/i18n_audit.py

Signs in as the dev-seed admin, renders each page in French and prints text nodes
and attributes that the dictionary in backend/i18n_fr.py does not cover yet.
Names, numbers and codes show up too; ignore those.
"""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'backend'))
os.chdir(os.path.join(os.path.dirname(__file__), '..', 'backend'))

from app import app  # noqa: E402
from i18n import _ATTR, _SKIP_NEXT, _TOKENS  # noqa: E402
from i18n_fr import FR  # noqa: E402

PAGES = ['/dashboard', '/events', '/teams-dir', '/rankings', '/drive-team-briefing', '/analytics', '/picklist',
         '/quality', '/season-form', '/scouts', '/members', '/admin-hub', '/profile', '/match-scout/new',
         '/pit-scout/new', '/match-scout/1', '/does-not-exist']
FRENCH = set(FR.values())
WORDY = re.compile(r'[A-Za-z]{3,}')


def leftovers(doc):
    found, skip = [], False
    parts = _TOKENS.split(doc)
    for i, part in enumerate(parts):
        if not part:
            continue
        if i % 2 == 1:
            if part[:9].lower().startswith(('<script', '<style', '<textarea', '<!--')):
                continue
            found += [m.group(2) for m in _ATTR.finditer(part)]
            skip = part[1] != '/' and bool(_SKIP_NEXT.search(part))
        else:
            if not skip:
                found.append(part)
            skip = False
    out = []
    for text in found:
        key = ' '.join(text.split())
        if key and WORDY.search(key) and key not in FRENCH and key not in FR:
            out.append(key)
    return out


def main():
    c = app.test_client()
    c.set_cookie('lang', 'fr')
    c.post('/api/auth/login', json={'email': 'admin@example.test', 'password': 'dev-password-6622'},
           headers={'Origin': 'http://localhost'})
    seen = set()
    c2 = app.test_client()
    c2.set_cookie('lang', 'fr')
    pages = [(c, p) for p in PAGES] + [(c2, '/login')]
    for client, page in pages:
        r = client.get(page)
        new = [t for t in dict.fromkeys(leftovers(r.get_data(as_text=True))) if t not in seen]
        seen.update(new)
        if new:
            print(f'\n{page} ({r.status_code})')
            for t in new:
                print('   ', t)


if __name__ == '__main__':
    main()
