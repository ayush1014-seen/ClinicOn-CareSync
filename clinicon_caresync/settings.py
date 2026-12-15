import os

if os.environ.get('RENDER') == 'true':
    # Render's existing service is backed by its persistent PostgreSQL database.
    from django.core.exceptions import ImproperlyConfigured

    if not os.environ.get('DATABASE_URL', '').strip() or not os.environ.get('SECRET_KEY', '').strip():
        raise ImproperlyConfigured('Render requires DATABASE_URL and SECRET_KEY.')
    os.environ.update(DB_ENGINE='postgresql', DEBUG='false', USE_PROXY_SSL_HEADER='true')
    from .settings_prod import *

    host = os.environ.get('RENDER_EXTERNAL_HOSTNAME')
    if host and host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(host)
    APP_BASE_URL = os.environ.get('APP_BASE_URL') or os.environ.get('RENDER_EXTERNAL_URL') or APP_BASE_URL
    if EMAIL_BACKEND == 'django.core.mail.backends.console.EmailBackend':
        EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
else:
    from .settings_base import *
