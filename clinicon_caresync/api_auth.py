from rest_framework import authentication, exceptions

from apps.accounts.models import User
from clinicon_caresync.auth_utils import get_session_user
from clinicon_caresync.services.jwt_service import JWTServiceError, decode_token


class ClinicOnJWTAuthentication(authentication.BaseAuthentication):
    keyword = 'Bearer'

    def authenticate(self, request):
        auth_header = authentication.get_authorization_header(request).decode('utf-8')
        if not auth_header:
            return None
        parts = auth_header.split()
        if len(parts) != 2 or parts[0].lower() != self.keyword.lower():
            raise exceptions.AuthenticationFailed('Authorization header must use Bearer tokens.')
        token = parts[1]
        try:
            payload = decode_token(token, expected_type='access')
        except JWTServiceError as exc:
            raise exceptions.AuthenticationFailed(str(exc)) from exc
        user = User.objects.filter(id=payload.get('sub'), is_active=True).first()
        if user is None:
            raise exceptions.AuthenticationFailed('The token user is not available.')
        return user, payload


class ClinicOnSessionAuthentication(authentication.BaseAuthentication):
    def authenticate(self, request):
        user = get_session_user(request)
        if user is None:
            return None
        return user, {'type': 'session'}
