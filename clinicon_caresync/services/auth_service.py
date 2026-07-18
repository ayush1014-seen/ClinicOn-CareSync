from django.db.models import Q

from apps.accounts.models import User

from clinicon_caresync.auth_utils import verify_password

from .jwt_service import JWTServiceError, decode_token, issue_token_pair, revoke_refresh_token


class AuthServiceError(Exception):
    pass


def authenticate_user(identifier, password):
    identifier = (identifier or '').strip()
    if not identifier or not password:
        return None
    user = User.objects.filter(Q(email__iexact=identifier) | Q(username__iexact=identifier)).first()
    if user is None or not user.is_active:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


def serialize_user_payload(user):
    return {
        'id': user.id,
        'username': user.username,
        'email': user.email,
        'phone': user.phone,
        'role': user.role,
        'is_active': user.is_active,
    }


def issue_auth_tokens(user):
    token_pair = issue_token_pair(user)
    token_pair['user'] = serialize_user_payload(user)
    return token_pair


def refresh_auth_tokens(refresh_token):
    try:
        payload = decode_token(refresh_token, expected_type='refresh')
    except JWTServiceError as exc:
        raise AuthServiceError(str(exc)) from exc

    user = User.objects.filter(id=payload.get('sub'), is_active=True).first()
    if user is None:
        raise AuthServiceError('The token user is no longer active.')

    try:
        revoke_refresh_token(refresh_token)
    except JWTServiceError as exc:
        raise AuthServiceError(str(exc)) from exc
    return issue_auth_tokens(user)
