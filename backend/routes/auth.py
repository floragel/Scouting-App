import datetime
import secrets

import cloudinary.uploader
from flask import Blueprint, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from models import Team, User, db, utcnow
from security import (PUBLISHED_DEFAULT_PASSWORDS, clear_rate_limit, client_ip, current_user, hash_token, login_required,
                      login_user, logout_user, normalize_email, password_problem, rate_limited,
                      valid_email)
from uploads import upload_image, UploadError

auth_bp = Blueprint('auth', __name__)

# A hash to compare against when the email does not exist (constant-time-ish login)
_DUMMY_HASH = generate_password_hash(secrets.token_hex(16))


def _json():
    return request.get_json(silent=True) or {}


@auth_bp.route('/api/auth/register', methods=['POST'])
def register():
    data = _json()
    email = normalize_email(data.get('email'))
    password = data.get('password') or ''
    name = (data.get('name') or '').strip()[:100]

    if rate_limited(f'register:{client_ip()}', 10, 3600):
        return jsonify({'error': 'Too many accounts created from this network. Try again later.'}), 429
    if not name or not email or not password:
        return jsonify({'error': 'Name, email and password are required'}), 400
    if not valid_email(email):
        return jsonify({'error': 'Please enter a valid email address'}), 400
    problem = password_problem(password)
    if problem:
        return jsonify({'error': problem}), 400
    if User.query.filter(db.func.lower(User.email) == email).first():
        return jsonify({'error': 'An account with this email already exists'}), 409

    user = User(email=email, name=name, password_hash=generate_password_hash(password),
                role='Stand Scout', status='pending',
                join_date=datetime.date.today().isoformat())
    db.session.add(user)
    db.session.flush()
    login_user(user)
    db.session.commit()
    return jsonify({'message': 'Account created', 'user': user.to_dict(include_private=True)}), 201


@auth_bp.route('/api/auth/login', methods=['POST'])
def login():
    data = _json()
    email = normalize_email(data.get('email'))
    password = data.get('password') or ''

    bucket_ip = f'login-ip:{client_ip()}'
    bucket_email = f'login-email:{email}'
    if rate_limited(bucket_ip, 30, 900) or rate_limited(bucket_email, 8, 900):
        return jsonify({'error': 'Too many login attempts. Wait 15 minutes and try again.'}), 429

    user = User.query.filter(db.func.lower(User.email) == email).first() if email else None
    if user is None:
        check_password_hash(_DUMMY_HASH, password)
        return jsonify({'error': 'Invalid email or password'}), 401
    if not check_password_hash(user.password_hash, password):
        return jsonify({'error': 'Invalid email or password'}), 401

    clear_rate_limit(bucket_email)
    login_user(user)
    if password in PUBLISHED_DEFAULT_PASSWORDS or len(password) < 8:
        session['must_change_pw'] = True
    db.session.commit()
    return jsonify({'message': 'Logged in', 'user': user.to_dict(include_private=True),
                    'redirect': '/profile?change_password=1' if session.get('must_change_pw')
                    else ('/dashboard' if user.is_active_member else '/onboarding')}), 200


@auth_bp.route('/api/auth/logout', methods=['POST'])
def logout():
    logout_user()
    return jsonify({'message': 'Logged out'}), 200


@auth_bp.route('/api/auth/forgot-password', methods=['POST'])
def forgot_password():
    """There is no email server: tell the user to ask an admin.

    Admins generate a one-time reset link from the Admin Hub
    (POST /api/admin/users/<id>/reset-link). The link is never returned
    to an anonymous requester — doing so allowed anyone to take over
    any account just by knowing its email.
    """
    return jsonify({'message': 'Ask a team admin (Admin Hub → Members → Reset password) '
                               'to generate a reset link for you.'}), 200


@auth_bp.route('/api/auth/reset-password', methods=['POST'])
def reset_password():
    data = _json()
    token = data.get('token') or ''
    new_password = data.get('new_password') or ''

    if rate_limited(f'reset:{client_ip()}', 20, 3600):
        return jsonify({'error': 'Too many attempts. Try again later.'}), 429
    if not token:
        return jsonify({'error': 'Reset token missing'}), 400
    problem = password_problem(new_password)
    if problem:
        return jsonify({'error': problem}), 400

    user = User.query.filter_by(reset_token=hash_token(token)).first()
    if user is None or not user.reset_token_expiry or user.reset_token_expiry < utcnow():
        return jsonify({'error': 'This reset link is invalid or has expired. Ask an admin for a new one.'}), 400

    user.password_hash = generate_password_hash(new_password)
    user.reset_token = None
    user.reset_token_expiry = None
    user.session_version = (user.session_version or 0) + 1
    db.session.commit()
    return jsonify({'message': 'Password updated. You can now sign in.'}), 200


@auth_bp.route('/api/user/me', methods=['GET', 'PUT'])
@login_required
def user_me():
    user = current_user()
    if request.method == 'GET':
        return jsonify(user.to_dict(include_private=True, include_team_code=user.is_admin)), 200

    data = _json()
    if 'name' in data:
        name = (data.get('name') or '').strip()[:100]
        if not name:
            return jsonify({'error': 'Name cannot be empty'}), 400
        user.name = name

    wants_email_change = 'email' in data and normalize_email(data['email']) != user.email
    wants_password_change = bool(data.get('new_password'))
    if wants_email_change or wants_password_change:
        # Sensitive changes require the current password
        if not check_password_hash(user.password_hash, data.get('current_password') or ''):
            return jsonify({'error': 'Current password is incorrect'}), 400

    if wants_email_change:
        email = normalize_email(data['email'])
        if not valid_email(email):
            return jsonify({'error': 'Please enter a valid email address'}), 400
        if User.query.filter(db.func.lower(User.email) == email, User.id != user.id).first():
            return jsonify({'error': 'That email is already used by another account'}), 409
        user.email = email

    if wants_password_change:
        problem = password_problem(data['new_password'])
        if problem:
            return jsonify({'error': problem}), 400
        user.password_hash = generate_password_hash(data['new_password'])
        user.session_version = (user.session_version or 0) + 1
        login_user(user)  # keep this device signed in, log out the others
        session.pop('must_change_pw', None)

    db.session.commit()
    return jsonify({'message': 'Profile updated', 'user': user.to_dict(include_private=True)}), 200


@auth_bp.route('/api/user/upload-profile-picture', methods=['POST'])
@login_required
def upload_profile_picture():
    user = current_user()
    file = request.files.get('profile_picture')
    try:
        url = upload_image(file, folder='profiles', public_id=f'user_{user.id}', overwrite=True)
    except UploadError as e:
        return jsonify({'error': str(e)}), 400
    user.profile_picture = url
    db.session.commit()
    return jsonify({'message': 'Profile picture updated', 'url': url}), 200


@auth_bp.route('/api/team/join', methods=['POST'])
@login_required
def join_team():
    user = current_user()
    data = _json()
    access_code = (data.get('access_code') or '').strip()
    try:
        team_number = int(data.get('team_number'))
    except (TypeError, ValueError):
        return jsonify({'error': 'Enter a valid team number'}), 400

    if rate_limited(f'join:{user.id}', 10, 3600) or rate_limited(f'join-ip:{client_ip()}', 30, 3600):
        return jsonify({'error': 'Too many attempts. Try again in an hour.'}), 429

    team = Team.query.filter_by(team_number=team_number).first()
    if team is None or not team.access_code or \
            not secrets.compare_digest(team.access_code.upper(), access_code.upper()):
        return jsonify({'error': 'Team number or access code is incorrect'}), 403

    user.team_id = team.id
    user.status = 'pending'
    db.session.commit()
    return jsonify({'message': 'Request sent! An admin of your team must approve you.'}), 200


@auth_bp.route('/api/auth/setup-admin', methods=['POST'])
def setup_admin():
    """Bootstrap the first admin of a team. Disabled unless SETUP_SECRET is set.

    Remove SETUP_SECRET from the environment once your first admin exists.
    """
    import os
    from security import generate_access_code
    expected = os.environ.get('SETUP_SECRET', '')
    if not expected:
        return jsonify({'error': 'Setup endpoint is disabled.'}), 403
    if rate_limited(f'setup:{client_ip()}', 5, 3600):
        return jsonify({'error': 'Too many attempts.'}), 429
    data = _json()
    if not secrets.compare_digest(str(data.get('setup_secret') or ''), expected):
        return jsonify({'error': 'Invalid setup secret'}), 401
    email = normalize_email(data.get('email'))
    user = User.query.filter(db.func.lower(User.email) == email).first()
    if user is None:
        return jsonify({'error': 'User not found. Register an account first.'}), 404
    try:
        team_number = int(data.get('team_number'))
    except (TypeError, ValueError):
        return jsonify({'error': 'Invalid team number'}), 400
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
    return jsonify({'message': f'{email} is now an Admin.', 'team_access_code': team.access_code}), 200
