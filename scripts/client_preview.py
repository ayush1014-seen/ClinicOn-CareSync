"""Start a loopback-only, isolated ClinicOn demonstration on port 8001."""
import os
import secrets
import sys
from datetime import timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
os.environ.update(
    DJANGO_SETTINGS_MODULE='clinicon_caresync.settings_demo',
    CLINIC_DEMO_DATABASE_URL='', DB_ENGINE='sqlite', DEBUG='true',
    ALLOWED_HOSTS='127.0.0.1,localhost', SECRET_KEY=secrets.token_urlsafe(48),
    JWT_SECRET_KEY=secrets.token_urlsafe(48), SECURE_SSL_REDIRECT='false',
    CSRF_COOKIE_SECURE='false', SESSION_COOKIE_SECURE='false',
    CSRF_TRUSTED_ORIGINS='http://127.0.0.1:8001,http://localhost:8001',
    APP_BASE_URL='http://127.0.0.1:8001',
)

import django

django.setup()
from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.management import call_command
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User, SystemSetting, DoctorRegistrationRequest
from apps.appointments.models import Appointment
from apps.doctors.models import Doctor
from apps.operations.models import Ticket, Notice
from apps.patients.models import Patient
from clinicon_caresync.auth_utils import LOGIN_PATHS

settings.SESSION_COOKIE_NAME = 'clinic_presentation'
settings.CSRF_COOKIE_NAME = 'clinic_presentation_csrf'


@transaction.atomic
def configure():
    if not SystemSetting.objects.filter(setting_key='hospital_name',
                                        setting_value='ClinicOn CareSync (Demonstration)').exists():
        raise RuntimeError('Expected an isolated ClinicOn sample database.')
    now = timezone.localtime()
    staff = User.objects.get(email='staff1@example.invalid')
    doctor = Doctor.objects.get(user__email='doctor1@example.invalid')
    admin, _ = User.objects.get_or_create(email='admin1@example.invalid', defaults={
        'username': 'Anita Desai', 'role': 'admin', 'created_at': now, 'password_hash': make_password(None),
    })
    folder = BASE / 'output' / 'clinic-demo'
    folder.mkdir(parents=True, exist_ok=True)
    access = folder / 'local-access.txt'
    if not access.exists():
        lines = ['ClinicOn | Private local presentation only', 'Use one browser profile per simultaneous role.', '']
        for account in [admin, doctor.user, User.objects.get(email='patient1@example.invalid'), staff]:
            password = secrets.token_urlsafe(18)
            account.password_hash = make_password(password)
            account.save(update_fields=['password_hash'])
            lines.extend([account.role.title() + ' | http://127.0.0.1:8001' + LOGIN_PATHS[account.role],
                          account.username, password, ''])
        with access.open('x', encoding='utf-8') as f:
            f.write('\n'.join(lines))
    DoctorRegistrationRequest.objects.get_or_create(
        email='applicant1@example.invalid', defaults=dict(
            full_name='Ishita Kulkarni', phone='0000010011', department_id=doctor.department_id,
            specialization='Family Medicine', license_no='SIM-GJ-7419', years_experience=9,
            consultation_fee=650, availability='Mon-Sat 09:00-15:00', bio='Family medicine and preventive care.',
            password_hash=make_password(None), status='pending', created_at=now-timedelta(hours=2)))
    if not Ticket.objects.filter(day=now.date()).exists():
        for i, number in enumerate([1, 6, 11, 16]):
            patient = Patient.objects.get(user__email=f'patient{number}@example.invalid')
            visit = Appointment.objects.create(
                patient=patient, doctor=doctor, scheduled_at=now.replace(hour=10+i, minute=0, second=0, microsecond=0),
                status='confirmed', reason=['Annual wellness review', 'Review of laboratory reports',
                                            'Follow-up consultation', 'New patient consultation'][i],
                created_at=now-timedelta(days=2))
            Ticket.objects.create(patient=patient, doctor=doctor, created_by=staff, day=now.date(),
                                  appointment=visit, number=i+1, status='serving' if not i else 'waiting')
            Notice.objects.create(sender=staff, recipient=patient.user, subject='Reception check-in',
                                  body=f'Your queue number is {i+1}. Please wait near reception.', due=now)


if __name__ == '__main__':
    db = settings.DATABASES['default']
    if db['ENGINE'] != 'django.db.backends.sqlite3' or db['NAME'] != BASE / 'db' / 'clinic_demo.sqlite3':
        raise RuntimeError('Local demonstration database required.')
    call_command('migrate', interactive=False, verbosity=0)
    if not User.objects.exists():
        call_command('seed_clinic_demo', apply=True)
    configure()
    call_command('runserver', '127.0.0.1:8001', use_reloader=False)
