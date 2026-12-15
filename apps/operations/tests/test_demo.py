from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db.models import Sum
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import PasswordResetOTP, User
from apps.billing.models import Invoice
from apps.operations.models import MedicineLot, StockMovement
from apps.records.models import RecordAttachment


class SampleDataTests(TestCase):
    def test_preview_and_normal_database_protection(self):
        call_command('seed_clinic_demo', stdout=StringIO())
        with self.assertRaises(CommandError):
            call_command('seed_clinic_demo', apply=True)
        self.assertFalse(User.objects.exists())

    def test_linked_sample_and_repeat_protection(self):
        with TemporaryDirectory() as media, self.settings(ISOLATED_CLINIC_DEMO=True, MEDIA_ROOT=Path(media)):
            call_command('seed_clinic_demo', apply=True, stdout=StringIO())
            with self.assertRaises(CommandError):
                call_command('seed_clinic_demo', apply=True)
            self.assertEqual(User.objects.filter(role='patient').count(), 20)
            self.assertFalse(PasswordResetOTP.objects.filter(expires_at__gte=timezone.now()).exists())
            self.assertEqual(len(list(Path(media).rglob('*.txt'))), 20)
            for attachment in RecordAttachment.objects.select_related('record__appointment'):
                self.assertTrue((Path(media) / attachment.file_path).is_file())
                self.assertEqual(attachment.record.patient_id, attachment.record.appointment.patient_id)
            for invoice in Invoice.objects.select_related('appointment'):
                self.assertEqual(invoice.patient_id, invoice.appointment.patient_id)
                paid = invoice.payment_set.aggregate(total=Sum('amount'))['total']
                self.assertEqual(invoice.status, 'paid' if paid == invoice.total_amount else 'partial')
            for lot in MedicineLot.objects.all():
                self.assertEqual(lot.quantity, StockMovement.objects.filter(lot=lot).aggregate(total=Sum('delta'))['total'])
