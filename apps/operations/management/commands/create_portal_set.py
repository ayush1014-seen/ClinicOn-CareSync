"""Create four independent portal accounts, returning only an RSA-encrypted receipt."""
import base64
import hashlib
import json
import os
import secrets
import subprocess
import tempfile
from clinicon_caresync.forms import PROFILE_PLACEHOLDER_DOB

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.departments.models import Department
from apps.doctors.models import Doctor
from apps.patients.models import Patient


def seal(public_key, plaintext):
    # The recipient holds the private key. Never print or store plaintext in logs.
    with tempfile.TemporaryDirectory() as directory:
        path = os.path.join(directory, 'recipient.der')
        with open(path, 'wb') as key:
            key.write(public_key)
        result = subprocess.run([
            'openssl', 'pkeyutl', '-encrypt', '-pubin', '-inkey', path, '-keyform', 'DER',
            '-pkeyopt', 'rsa_padding_mode:oaep', '-pkeyopt', 'rsa_oaep_md:sha256',
            '-pkeyopt', 'rsa_mgf1_md:sha256',
        ], input=plaintext, capture_output=True, check=True, timeout=10)
    if len(result.stdout) < 256:
        raise CommandError('A 2048-bit or stronger RSA key is required.')
    return base64.b64encode(result.stdout).decode('ascii')


class Command(BaseCommand):
    help = 'Create four private workspace accounts for an authorized operator using a public RSA key.'

    def add_arguments(self, parser):
        parser.add_argument('--recipient', required=True, help='Base64-encoded DER SubjectPublicKeyInfo')
        parser.add_argument('--include-admin', action='store_true')

    def handle(self, *args, **options):
        if not options['include_admin']:
            raise CommandError('Explicit approval for administrator access is required.')
        key = base64.b64decode(options['recipient'], validate=True)
        suffix = hashlib.sha256(key).hexdigest()[:10]
        roles = ('admin', 'doctor', 'staff', 'patient')
        names = {role: f'clinic.{role}.{suffix}' for role in roles}
        if User.objects.filter(username__in=names.values()).exists():
            self.stdout.write('Account group already exists. No changes.')
            return
        department = Department.objects.order_by('pk').first()
        if not department:
            raise CommandError('A department is required.')
        passwords = {role: secrets.token_urlsafe(21) for role in roles}
        receipt = seal(key, json.dumps(passwords, separators=(',', ':')).encode())
        now = timezone.now()
        with transaction.atomic():
            users = {role: User.objects.create(
                username=name, email=f'{name}@example.invalid', role=role,
                created_at=now, password_hash=make_password(passwords[role]),
            ) for role, name in names.items()}
            Doctor.objects.create(
                user=users['doctor'], department=department, license_no='', specialization='Unassigned',
                years_experience=0, consultation_fee=0, availability='', is_listed=False,
                bio='Private workspace. No clinical credentials supplied.',
            )
            Patient.objects.create(
                user=users['patient'], gender='', blood_group='', date_of_birth=PROFILE_PLACEHOLDER_DOB,
            )
        self.stdout.write(f'Created four accounts. Group {suffix}. Encrypted receipt: {receipt}')
