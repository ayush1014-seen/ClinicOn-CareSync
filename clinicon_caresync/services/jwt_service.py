import base64
import hashlib
import hmac
import json
from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone


class JWTServiceError(Exception):
    pass


REFRESH_CACHE_PREFIX = 'clinicon:jwt:refresh:'


def _b64_encode(value):
    return base64.urlsafe_b64encode(value).rstrip(b'=').decode('ascii')


def _b64_decode(value):
    padding = '=' * (-len(value) % 4)
    return base64.urlsafe_b64decode(f'{value}{padding}')


def _sign(signing_input):
    secret = getattr(settings, 'JWT_SECRET_KEY', settings.SECRET_KEY).encode('utf-8')
    return hmac.new(secret, signing_input.encode('ascii'), hashlib.sha256).digest()


def _encode(payload):
    header = {'alg': 'HS256', 'typ': 'JWT'}
    header_segment = _b64_encode(json.dumps(header, separators=(',', ':'), sort_keys=True).encode('utf-8'))
    payload_segment = _b64_encode(json.dumps(payload, separators=(',', ':'), sort_keys=True).encode('utf-8'))
    signing_input = f'{header_segment}.{payload_segment}'
    signature_segment = _b64_encode(_sign(signing_input))
    return f'{signing_input}.{signature_segment}'


def _decode(token):
    try:
        header_segment, payload_segment, signature_segment = token.split('.')
    except ValueError as exc:
        raise JWTServiceError('Token format is invalid.') from exc

    signing_input = f'{header_segment}.{payload_segment}'
    expected_signature = _b64_encode(_sign(signing_input))
    if not hmac.compare_digest(signature_segment, expected_signature):
        raise JWTServiceError('Token signature is invalid.')

    try:
        payload = json.loads(_b64_decode(payload_segment).decode('utf-8'))
    except Exception as exc:
        raise JWTServiceError('Token payload could not be decoded.') from exc

    now = int(timezone.now().timestamp())
    leeway = int(getattr(settings, 'JWT_CLOCK_SKEW_SECONDS', 30))
    exp = payload.get('exp')
    nbf = payload.get('nbf', payload.get('iat'))
    if not isinstance(exp, int) or exp < now - leeway:
        raise JWTServiceError('Token has expired.')
    if not isinstance(nbf, int) or nbf > now + leeway:
        raise JWTServiceError('Token is not active yet.')
    if payload.get('iss') != getattr(settings, 'JWT_ISSUER', 'clinicon-caresync'):
        raise JWTServiceError('Token issuer is invalid.')
    if payload.get('aud') != getattr(settings, 'JWT_AUDIENCE', 'clinicon-caresync-api'):
        raise JWTServiceError('Token audience is invalid.')
    return payload


def _refresh_cache_key(jti):
    return f'{REFRESH_CACHE_PREFIX}{jti}'


def _store_refresh_token(payload):
    jti = payload.get('jti')
    exp = payload.get('exp')
    if not jti or not exp:
        return
    ttl = max(int(exp - timezone.now().timestamp()), 60)
    cache.set(_refresh_cache_key(jti), str(payload.get('sub')), ttl)


def revoke_refresh_token(refresh_token):
    payload = decode_token(refresh_token, expected_type='refresh')
    cache.delete(_refresh_cache_key(payload.get('jti')))
    return payload


def issue_token_pair(user):
    now = timezone.now()
    issuer = getattr(settings, 'JWT_ISSUER', 'clinicon-caresync')
    audience = getattr(settings, 'JWT_AUDIENCE', 'clinicon-caresync-api')
    base_payload = {
        'sub': user.id,
        'role': user.role,
        'email': user.email,
        'name': user.username,
        'iss': issuer,
        'aud': audience,
        'iat': int(now.timestamp()),
        'nbf': int(now.timestamp()),
    }
    access_payload = {
        **base_payload,
        'jti': uuid4().hex,
        'type': 'access',
        'exp': int((now + timedelta(minutes=getattr(settings, 'JWT_ACCESS_MINUTES', 30))).timestamp()),
    }
    refresh_payload = {
        **base_payload,
        'jti': uuid4().hex,
        'type': 'refresh',
        'exp': int((now + timedelta(days=getattr(settings, 'JWT_REFRESH_DAYS', 7))).timestamp()),
    }
    _store_refresh_token(refresh_payload)
    return {
        'access': _encode(access_payload),
        'refresh': _encode(refresh_payload),
        'access_expires_in': getattr(settings, 'JWT_ACCESS_MINUTES', 30) * 60,
        'refresh_expires_in': getattr(settings, 'JWT_REFRESH_DAYS', 7) * 86400,
    }


def decode_token(token, expected_type='access'):
    payload = _decode(token)
    if expected_type and payload.get('type') != expected_type:
        raise JWTServiceError(f'Expected a {expected_type} token.')
    if expected_type == 'refresh':
        cached_user_id = cache.get(_refresh_cache_key(payload.get('jti')))
        if cached_user_id != str(payload.get('sub')):
            raise JWTServiceError('Refresh token is no longer active.')
    return payload
