"""An opt-in sandbox. Never inherit the normal application database."""
import os

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

from .settings_base import *

ISOLATED_CLINIC_DEMO = True
MEDIA_ROOT = BASE_DIR / 'output' / 'clinic-demo' / 'media'
EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
demo_url = os.environ.get('CLINIC_DEMO_DATABASE_URL', '').strip()
if demo_url:
    if demo_url == os.environ.get('DATABASE_URL', '').strip():
        raise ImproperlyConfigured('Use a separate demonstration database.')
    demo_db = dj_database_url.parse(demo_url, ssl_require=True)
    if demo_db['ENGINE'] != 'django.db.backends.postgresql' or not demo_db.get('NAME'):
        raise ImproperlyConfigured('Expected a dedicated PostgreSQL demo database.')
    DATABASES = {'default': demo_db}
else:
    DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3',
                             'NAME': BASE_DIR / 'db' / 'clinic_demo.sqlite3'}}
