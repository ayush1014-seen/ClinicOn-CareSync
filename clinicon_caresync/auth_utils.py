from functools import wraps
from urllib.parse import quote

from django.conf import settings
from django.contrib.auth.hashers import check_password
from django.shortcuts import redirect

from apps.accounts.models import User

DEMO_PASSWORD = 'demo123'
SESSION_USER_ID = 'app_user_id'
SESSION_USER_NAME = 'app_user_name'
SESSION_USER_ROLE = 'app_user_role'
SESSION_AGE_SECONDS = getattr(settings, 'SESSION_COOKIE_AGE', 60 * 60 * 6)


def get_role_dashboard_url(user):
    if user.role == 'staff':
        return '/dashboard/operations/reception/'
    if user.role == 'admin':
        return '/dashboard/admin/'
    if user.role == 'doctor':
        return '/dashboard/doctor/'
    return '/dashboard/patient/'


LOGIN_PATHS = {
    'patient': '/login',
    'doctor': '/doctor/login',
    'admin': '/admin/login',
    'staff': '/staff/login',
}


def portal_login_url(next_path=''):
    role = 'patient'
    for section, candidate in [('admin', 'admin'), ('doctor', 'doctor'), ('operations', 'staff')]:
        if next_path.startswith(f'/dashboard/{section}/'):
            role = candidate
            break
    suffix = f'?next={quote(next_path)}' if next_path else ''
    return LOGIN_PATHS[role] + suffix


def verify_password(raw_password, stored_password_hash):
    if settings.DEBUG and stored_password_hash == 'pbkdf2:sha256:demo':
        return raw_password == DEMO_PASSWORD
    return check_password(raw_password, stored_password_hash)


def login_session_user(request, user):
    request.session.cycle_key()
    request.session[SESSION_USER_ID] = user.id
    request.session[SESSION_USER_NAME] = user.username
    request.session[SESSION_USER_ROLE] = user.role
    request.session.set_expiry(SESSION_AGE_SECONDS)
    request.session.modified = True
    request._app_user = user


def logout_session_user(request):
    if hasattr(request, '_app_user'):
        delattr(request, '_app_user')
    request.session.flush()


def get_session_user(request):
    if hasattr(request, '_app_user'):
        return request._app_user

    user_id = request.session.get(SESSION_USER_ID)
    if not user_id:
        return None

    user = User.objects.filter(id=user_id, is_active=True).first()
    if user is None:
        logout_session_user(request)
        return None

    request._app_user = user
    return user


def login_required(view_func):
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if get_session_user(request) is None:
            return redirect(portal_login_url(request.get_full_path()))
        return view_func(request, *args, **kwargs)

    return wrapped


def role_required(*allowed_roles):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            user = get_session_user(request)
            if user is None:
                return redirect(portal_login_url(request.get_full_path()))
            if user.role not in allowed_roles:
                return redirect(get_role_dashboard_url(user))
            return view_func(request, *args, **kwargs)

        return wrapped

    return decorator
