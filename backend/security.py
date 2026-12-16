"""Authentication, authorization and request-hardening helpers."""
import datetime
import functools
import hashlib
import re
import secrets
import string

from flask import g, jsonify, redirect, request, session, url_for
from sqlalchemy import func

from models import AuthAttempt, User, db, utcnow

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD_LENGTH = 8
# Default passwords that were published in old setup scripts of this repo.
# Accounts still using one must choose a new password before doing anything else.
PUBLISHED_DEFAULT_PASSWORDS = {'Stan2026!', 'FRC6622!'}


# ─── Current user ──────────────────────────────────────────────────────────

def current_user():
    """Return the logged-in User (cached per request) or None.

    A session is rejected if the user's ``session_version`` changed since login
    (password changed / reset), which logs out every other device.
    """
    if 'current_user' in g:
        return g.current_user
    user = None
    uid = session.get('user_id')
    if uid is not None:
        user = db.session.get(User, uid)
        if user is None or session.get('sv', 0) != (user.session_version or 0):
            session.clear()
            user = None
    g.current_user = user
    return user


def login_user(user):
    """Start a fresh session (prevents session fixation)."""
    session.clear()
    session.permanent = True
    session['user_id'] = user.id
    session['sv'] = user.session_version or 0
    user.last_login = utcnow()
    g.current_user = user


def must_change_password():
    return bool(session.get('must_change_pw'))


def _force_password_change():
    if must_change_password() and not request.path.startswith('/api/') and request.path != '/profile':
        return redirect(url_for('pages.profile_view', change_password=1))
    return None


def logout_user():
    session.clear()
    g.current_user = None


def _wants_json():
    return request.path.startswith('/api/') or request.is_json or \
        request.accept_mimetypes.best == 'application/json'


def _deny(status, message, redirect_to=None):
    if _wants_json() or redirect_to is None:
        return jsonify({'error': message}), status
    return redirect(redirect_to)


def login_required(view):
    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        if current_user() is None:
            return _deny(401, 'Not logged in', url_for('pages.login_view', next=request.full_path.rstrip('?')))
        return view(*args, **kwargs)
    return wrapper


def member_required(view):
    """Logged in AND an approved member of a team."""
    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        user = current_user()
        if user is None:
            return _deny(401, 'Not logged in', url_for('pages.login_view', next=request.full_path.rstrip('?')))
        if not user.is_active_member:
            return _deny(403, 'Your team membership is not approved yet', url_for('pages.onboarding_view'))
        return _force_password_change() or view(*args, **kwargs)
    return wrapper


def admin_required(view):
    """Approved member with an admin / lead role."""
    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        user = current_user()
        if user is None:
            return _deny(401, 'Not logged in', url_for('pages.login_view', next=request.full_path.rstrip('?')))
        if not user.is_active_member:
            return _deny(403, 'Your team membership is not approved yet', url_for('pages.onboarding_view'))
        if not user.is_admin:
            return _deny(403, 'Admin or lead role required', url_for('pages.dashboard_view'))
        return _force_password_change() or view(*args, **kwargs)
    return wrapper


# ─── Validation ────────────────────────────────────────────────────────────

def normalize_email(email):
    return (email or '').strip().lower()


def valid_email(email):
    return bool(email) and len(email) <= 120 and EMAIL_RE.match(email) is not None


def password_problem(password):
    """Return an error message or None."""
    if not password or len(password) < MIN_PASSWORD_LENGTH:
        return f'Password must be at least {MIN_PASSWORD_LENGTH} characters'
    if len(password) > 256:
        return 'Password is too long'
    return None


def generate_access_code(team_number):
    alphabet = string.ascii_uppercase + string.digits
    return ''.join(secrets.choice(alphabet) for _ in range(6)) + str(team_number)


def hash_token(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def client_ip():
    # On Vercel / Render the real client IP is the first X-Forwarded-For entry.
    fwd = request.headers.get('X-Forwarded-For', '')
    return fwd.split(',')[0].strip() if fwd else (request.remote_addr or 'unknown')


# ─── Rate limiting (DB backed so it works across serverless instances) ─────

def rate_limited(bucket, limit, window_seconds):
    """Record an attempt and return True if the bucket is over its limit."""
    try:
        since = utcnow() - datetime.timedelta(seconds=window_seconds)
        count = db.session.query(func.count(AuthAttempt.id)).filter(
            AuthAttempt.bucket == bucket, AuthAttempt.created_at >= since).scalar() or 0
        if count >= limit:
            return True
        db.session.add(AuthAttempt(bucket=bucket))
        # Opportunistic cleanup of old rows
        if secrets.randbelow(50) == 0:
            AuthAttempt.query.filter(
                AuthAttempt.created_at < utcnow() - datetime.timedelta(days=1)).delete()
        db.session.commit()
    except Exception:  # never lock people out because of the limiter itself
        db.session.rollback()
    return False


def clear_rate_limit(bucket):
    try:
        AuthAttempt.query.filter_by(bucket=bucket).delete()
        db.session.commit()
    except Exception:
        db.session.rollback()
