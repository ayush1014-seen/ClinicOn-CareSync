import base64
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase

from apps.accounts.models import User
from apps.departments.models import Department
from apps.doctors.models import Doctor
from apps.patients.models import Patient


class PrivatePortalTests(TestCase):
    @patch('apps.operations.management.commands.create_portal_set.seal', return_value='sealed')
    def test_private_accounts_and_repeat(self, seal):
        Department.objects.create(name='General')
        for _ in range(2):
            call_command('create_portal_set', recipient=base64.b64encode(b'fixture').decode(),
                         include_admin=True, stdout=StringIO())
        self.assertEqual(User.objects.count(), 4)
        self.assertEqual(seal.call_count, 1)
        self.assertEqual(Patient.objects.count(), 1)
        doctor = Doctor.objects.get()
        self.assertFalse(doctor.is_listed)
        for path in ['/appointments/', '/doctors/', '/api/doctors/']:
            self.assertNotContains(self.client.get(path), doctor.user.username)
