"""FRC Scouting App — Flask entry point (Vercel, Render, gunicorn, local)."""
import logging
import os
import secrets
import sys
from datetime import timedelta
from urllib.parse import urlparse

# Vercel runs this file from the repo root: make "from models import db" work.
BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.abspath(os.path.join(BACKEND_DIR, '..'))
sys.path.insert(0, BACKEND_DIR)

from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(ROOT_DIR, '.env'))

import cloudinary  # noqa: E402
from flask import Flask, jsonify, render_template, request, send_from_directory, session  # noqa: E402
from flask_migrate import Migrate  # noqa: E402
from werkzeug.exceptions import HTTPException  # noqa: E402

import i18n  # noqa: E402
from models import db, utcnow  # noqa: E402
from routes import register_blueprints  # noqa: E402
from security import current_user  # noqa: E402

APP_VERSION = '3.0.0'

logging.basicConfig(level=os.environ.get('LOG_LEVEL', 'INFO'))
log = logging.getLogger('scouting')

IS_PRODUCTION = os.environ.get('FLASK_ENV') == 'production' or bool(os.environ.get('VERCEL')) \
    or bool(os.environ.get('RENDER'))


def _database_url():
    url = os.environ.get('DATABASE_URL')
    if not url:
        db_path = os.path.join(ROOT_DIR, 'data', 'scouting.db')
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        return f'sqlite:///{db_path}'
    if url.startswith('postgres://'):
        url = url.replace('postgres://', 'postgresql://', 1)
    if url.startswith('postgresql://') and 'sslmode=' not in url and 'localhost' not in url:
        url += ('&' if '?' in url else '?') + 'sslmode=require'
    return url


def _secret_key():
    key = os.environ.get('SECRET_KEY')
    if key:
        return key
    if IS_PRODUCTION:
        raise RuntimeError('SECRET_KEY must be set in production (python -c "import secrets; print(secrets.token_hex(32))")')
    # Development: random per-process key (sessions reset on restart)
    log.warning('SECRET_KEY not set — using a random development key.')
    return secrets.token_hex(32)


def _allowed_origins():
    raw = os.environ.get('ALLOWED_ORIGINS', '')
    return {o.strip().rstrip('/') for o in raw.split(',') if o.strip()}


app = Flask(__name__,
            template_folder=os.path.join(BACKEND_DIR, 'templates'),
            static_folder=os.path.join(BACKEND_DIR, 'static'))
app.config.update(
    SECRET_KEY=_secret_key(),
    SQLALCHEMY_DATABASE_URI=_database_url(),
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    SQLALCHEMY_ENGINE_OPTIONS={'pool_pre_ping': True, 'pool_recycle': 280},
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_SECURE=IS_PRODUCTION,
    SESSION_COOKIE_NAME='scout_session',
    MAX_CONTENT_LENGTH=12 * 1024 * 1024,  # 12 MB uploads
    JSON_SORT_KEYS=False,
    ALLOWED_ORIGINS=_allowed_origins(),
    APP_VERSION=APP_VERSION,
)

cloudinary.config(secure=True)
db.init_app(app)
migrate = Migrate(app, db, directory=os.path.join(BACKEND_DIR, 'migrations'), render_as_batch=True)
register_blueprints(app)


# ─── Request hardening ────────────────────────────────────────────────────

UNSAFE_METHODS = {'POST', 'PUT', 'PATCH', 'DELETE'}


@app.before_request
def csrf_origin_check():
    """Reject cross-site state-changing requests (CSRF defence in depth).

    Browsers always send an Origin header on cross-site POST/fetch; it must
    match this host or an explicitly allowed origin (ALLOWED_ORIGINS).
    """
    if request.method not in UNSAFE_METHODS:
        return None
    origin = request.headers.get('Origin') or request.headers.get('Referer')
    if not origin:
        return None
    parsed = urlparse(origin)
    origin_base = f'{parsed.scheme}://{parsed.netloc}'.rstrip('/')
    if parsed.netloc == request.host or origin_base in app.config['ALLOWED_ORIGINS']:
        return None
    log.warning('Blocked cross-origin %s %s from %s', request.method, request.path, origin_base)
    return jsonify({'error': 'Cross-origin request blocked'}), 403


@app.before_request
def touch_last_active():
    """Update ``last_active`` at most once a minute per session."""
    if request.path.startswith(('/static', '/shared_assets', '/service-worker', '/manifest')):
        return
    user = current_user()
    if user is None:
        return
    now = utcnow()
    last = session.get('la')
    if last and now.timestamp() - last < 60:
        return
    session['la'] = now.timestamp()
    try:
        user.last_active = now
        db.session.commit()
    except Exception:
        db.session.rollback()


CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self' 'unsafe-inline' https://cdn.tailwindcss.com https://cdn.jsdelivr.net https://cdnjs.cloudflare.com",
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
    "font-src 'self' https://fonts.gstatic.com data:",
    "img-src 'self' data: blob: https://res.cloudinary.com https://www.thebluealliance.com https://*.githubusercontent.com"
    " https://fonts.gstatic.com",
    "connect-src 'self' https://cdn.tailwindcss.com https://cdn.jsdelivr.net https://cdnjs.cloudflare.com https://fonts.googleapis.com https://fonts.gstatic.com",
    "frame-src 'none'",
    "media-src 'self' blob:",
    "worker-src 'self'",
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "object-src 'none'",
])


@app.after_request
def security_headers(response):
    h = response.headers
    h.setdefault('X-Content-Type-Options', 'nosniff')
    h.setdefault('X-Frame-Options', 'DENY')
    h.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
    h.setdefault('Permissions-Policy', 'camera=(self), microphone=(), geolocation=()')
    h.setdefault('Content-Security-Policy', CSP)
    if IS_PRODUCTION:
        h.setdefault('Strict-Transport-Security', 'max-age=31536000; includeSubDomains')
    if request.path.startswith('/api/') and 'Cache-Control' not in h:
        h['Cache-Control'] = 'no-store'
    origin = request.headers.get('Origin')
    if origin and origin.rstrip('/') in app.config['ALLOWED_ORIGINS']:
        h['Access-Control-Allow-Origin'] = origin
        h['Access-Control-Allow-Credentials'] = 'true'
        h['Vary'] = 'Origin'
    return response


def _asset_fingerprint():
    """Short hash of the shared front-end files, so browsers and the service worker
    pick up new CSS/JS immediately after a deploy (used as ?v= on asset URLs)."""
    import hashlib
    h = hashlib.sha1(APP_VERSION.encode())
    shared = os.path.join(ROOT_DIR, 'frontend', 'shared')
    for name in sorted(os.listdir(shared)) if os.path.isdir(shared) else []:
        if name.endswith(('.js', '.css')):
            with open(os.path.join(shared, name), 'rb') as f:
                h.update(f.read())
    return h.hexdigest()[:10]


ASSET_VERSION = _asset_fingerprint()
app.config['ASSET_VERSION'] = ASSET_VERSION


@app.context_processor
def inject_globals():
    return {'app_version': ASSET_VERSION, 'current_user': current_user(), 'lang': i18n.current_lang(),
            'i18n_version': i18n.BUNDLE_VERSION, 'languages': i18n.LANGS}


@app.after_request
def translate_page(response):
    """French users get every HTML page already translated (see i18n.py)."""
    if response.mimetype != 'text/html' or response.direct_passthrough or response.status_code == 304:
        return response
    lang = i18n.current_lang()
    if lang != i18n.DEFAULT:
        response.set_data(i18n.translate_html(response.get_data(as_text=True), lang))
    response.headers['Content-Language'] = lang
    response.vary.add('Cookie')
    return response


@app.route('/i18n.js')
def i18n_bundle():
    lang = request.args.get('lang', i18n.DEFAULT)
    resp = app.response_class(i18n.client_bundle(lang if lang in i18n.LANGS else i18n.DEFAULT),
                              mimetype='application/javascript')
    resp.headers['Cache-Control'] = 'public, max-age=31536000, immutable' if request.args.get('v') else 'no-cache'
    return resp


@app.route('/api/language', methods=['POST'])
def set_language():
    lang = (request.get_json(silent=True) or {}).get('lang')
    if lang not in i18n.LANGS:
        return jsonify({'error': 'Unknown language'}), 400
    user = current_user()
    if user is not None:
        user.language = lang
        db.session.commit()
    resp = jsonify({'lang': lang})
    resp.set_cookie(i18n.COOKIE, lang, max_age=365 * 86400, samesite='Lax', secure=IS_PRODUCTION)
    return resp


# ─── Errors ───────────────────────────────────────────────────────────────

def _wants_json():
    return request.path.startswith('/api/') or request.is_json


@app.errorhandler(HTTPException)
def http_error(e):
    if _wants_json():
        return jsonify({'error': e.name, 'message': e.description}), e.code
    return render_template('error.html', code=e.code, title=e.name, message=e.description), e.code


@app.errorhandler(Exception)
def unhandled_error(e):
    log.exception('Unhandled error on %s %s', request.method, request.path)
    try:
        db.session.rollback()
    except Exception:
        pass
    msg = 'An unexpected error occurred. Please try again or contact an admin.'
    if _wants_json():
        return jsonify({'error': 'Internal Server Error', 'message': msg}), 500
    return render_template('error.html', code=500, title='Something went wrong', message=msg), 500


# ─── Misc routes ──────────────────────────────────────────────────────────

@app.route('/api/health')
def health_check():
    ok = True
    try:
        db.session.execute(db.text('SELECT 1'))
    except Exception:
        ok = False
    return jsonify({'status': 'healthy' if ok else 'degraded', 'database': ok,
                    'version': APP_VERSION}), 200 if ok else 503


@app.route('/shared_assets/<path:filename>')
def serve_shared_assets(filename):
    resp = send_from_directory(os.path.join(ROOT_DIR, 'frontend', 'shared'), filename)
    # Versioned URLs (?v=<hash>) can be cached for a long time; others must revalidate.
    resp.headers['Cache-Control'] = 'public, max-age=31536000, immutable' if request.args.get('v') else 'no-cache'
    return resp


# ─── CLI ──────────────────────────────────────────────────────────────────

@app.cli.command('vapid-keys')
def vapid_keys_command():
    """Generate the key pair for Web Push notifications (paste into your env vars)."""
    import base64
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.generate_private_key(ec.SECP256R1())
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b'=').decode()  # noqa: E731
    pub = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    print('VAPID_PUBLIC_KEY=' + b64(pub))
    print('VAPID_PRIVATE_KEY=' + b64(key.private_numbers().private_value.to_bytes(32, 'big')))


@app.cli.command('create-admin')
def create_admin_command():
    """Interactively create (or promote) an admin and their team."""
    import click
    from werkzeug.security import generate_password_hash
    from models import Team, User
    from security import generate_access_code, normalize_email, password_problem

    email = normalize_email(click.prompt('Email'))
    team_number = click.prompt('Team number', type=int)
    user = User.query.filter_by(email=email).first()
    if user is None:
        name = click.prompt('Full name')
        password = click.prompt('Password', hide_input=True, confirmation_prompt=True)
        problem = password_problem(password)
        if problem:
            raise click.ClickException(problem)
        user = User(email=email, name=name, password_hash=generate_password_hash(password))
        db.session.add(user)
    team = Team.query.filter_by(team_number=team_number).first()
    if team is None:
        team = Team(team_number=team_number, tba_key=f'frc{team_number}', team_name=f'Team {team_number}')
        db.session.add(team)
    if not team.access_code:
        team.access_code = generate_access_code(team_number)
    user.team = team
    user.role = 'Admin'
    user.status = 'active'
    db.session.commit()
    click.echo(f'{email} is now Admin of team {team_number}. Team access code: {team.access_code}')


if __name__ == '__main__':
    debug = os.environ.get('FLASK_DEBUG', '1') == '1' and not IS_PRODUCTION
    app.run(debug=debug, host=os.environ.get('HOST', '127.0.0.1'), port=int(os.environ.get('PORT', 5002)))
