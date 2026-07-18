from datetime import datetime, timedelta

from django.conf import settings
from django.utils import timezone

from .auth_utils import SESSION_USER_ID, logout_session_user

SESSION_ACTIVITY_KEY = 'session_last_activity'


class SessionActivityMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user_id = request.session.get(SESSION_USER_ID)
        idle_minutes = max(1, int(getattr(settings, 'SESSION_IDLE_MINUTES', 30)))
        if user_id:
            last_seen_value = request.session.get(SESSION_ACTIVITY_KEY)
            if last_seen_value:
                try:
                    last_seen = datetime.fromisoformat(last_seen_value)
                    if timezone.is_naive(last_seen):
                        last_seen = timezone.make_aware(last_seen, timezone.get_current_timezone())
                except ValueError:
                    last_seen = None
                if last_seen and timezone.now() - last_seen > timedelta(minutes=idle_minutes):
                    logout_session_user(request)
            if request.session.get(SESSION_USER_ID):
                request.session[SESSION_ACTIVITY_KEY] = timezone.now().isoformat()
                request.session.modified = True

        response = self.get_response(request)
        return response
