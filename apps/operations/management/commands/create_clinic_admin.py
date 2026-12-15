from getpass import getpass

from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.contrib.auth.hashers import make_password
from django.utils import timezone

from apps.accounts.models import User
from clinicon_caresync.forms import validate_password_strength


class Command(BaseCommand):
    help = 'Create the first ClinicOn application administrator interactively.'

    def handle(self, *args, **kwargs):
        if User.objects.filter(role='admin').exists():
            raise CommandError('A clinic administrator already exists.')
        name = input('Administrator name: ').strip()
        email = input('Email address: ').strip().lower()
        if not name or len(name) > 50 or User.objects.filter(username__iexact=name).exists():
            raise CommandError('Choose an unused name of up to 50 characters.')
        try:
            validate_email(email)
        except ValidationError as exc:
            raise CommandError('Enter a valid email address.') from exc
        if User.objects.filter(email__iexact=email).exists():
            raise CommandError('Email address already in use.')
        password = getpass('Password (at least 12 characters, letters and numbers): ')
        if password != getpass('Repeat password: ') or len(password.strip()) < 12:
            raise CommandError('Passwords must match and have at least 12 characters.')
        try:
            password = validate_password_strength(password)
        except ValidationError as exc:
            raise CommandError(exc.messages[0]) from exc
        User.objects.create(username=name, email=email, role='admin', password_hash=make_password(password),
                            is_active=True, created_at=timezone.now())
        self.stdout.write(self.style.SUCCESS('Clinic administrator created.'))

