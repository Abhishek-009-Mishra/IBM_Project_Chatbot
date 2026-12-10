"""Helpers shared by route modules."""

import hmac
import uuid
from functools import wraps

from flask import current_app, jsonify, request, session


def get_user_id() -> str:
    if not session.get('user_id'):
        session['user_id'] = str(uuid.uuid4())
        session.permanent = True
    return session['user_id']


def normalise_subject(value):
    v = (value or '').strip().lower()
    return v if v in current_app.config['SUBJECTS'] else None


def error(message: str, status: int = 400, **extra):
    return jsonify({'error': message, **extra}), status


def admin_required(fn):
    """If ADMIN_TOKEN is set, require it in the X-Admin-Token header (upload/delete/rebuild)."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        token = current_app.config.get('ADMIN_TOKEN')
        if token:
            supplied = request.headers.get('X-Admin-Token', '')
            if not hmac.compare_digest(supplied.encode(), token.encode()):
                return error('Admin token required or incorrect.', 401)
        return fn(*args, **kwargs)
    return wrapper
