from types import SimpleNamespace
from unittest.mock import patch

from django.core import mail
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.contrib.sessions.backends.signed_cookies import SessionStore

from clinicon_caresync.api_auth import ClinicOnJWTAuthentication, ClinicOnSessionAuthentication
from clinicon_caresync.mailer import build_email_html, send_platform_email
from clinicon_caresync.pdf_service import build_invoice_pdf, build_prescription_pdf
from clinicon_caresync.services.jwt_service import JWTServiceError, decode_token, issue_token_pair


class JWTServiceTests(SimpleTestCase):
    @override_settings(JWT_SECRET_KEY='unit-test-secret', JWT_ISSUER='clinicon-caresync', JWT_AUDIENCE='clinicon-caresync-api')
    def test_issue_and_decode_token_pair(self):
        user = SimpleNamespace(id=7, role='patient', email='patient@example.com', username='Test Patient')
        bundle = issue_token_pair(user)

        self.assertIn('access', bundle)
        self.assertIn('refresh', bundle)

        access_payload = decode_token(bundle['access'], expected_type='access')
        refresh_payload = decode_token(bundle['refresh'], expected_type='refresh')

        self.assertEqual(access_payload['sub'], 7)
        self.assertEqual(refresh_payload['role'], 'patient')
        self.assertIn('jti', access_payload)
        self.assertIn('jti', refresh_payload)

    @override_settings(JWT_SECRET_KEY='unit-test-secret', JWT_ISSUER='clinicon-caresync', JWT_AUDIENCE='clinicon-caresync-api')
    def test_wrong_token_type_raises(self):
        user = SimpleNamespace(id=8, role='doctor', email='doctor@example.com', username='Test Doctor')
        bundle = issue_token_pair(user)
        with self.assertRaises(JWTServiceError):
            decode_token(bundle['refresh'], expected_type='access')


class MailerTests(SimpleTestCase):
    @override_settings(
        EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
        DEFAULT_FROM_EMAIL='ClinicOn CareSync <no-reply@example.com>',
        DEFAULT_FROM_DISPLAY='ClinicOn CareSync',
        APP_BASE_URL='http://127.0.0.1:8000',
    )
    def test_send_platform_email_builds_html_message(self):
        sent = send_platform_email(
            'Appointment Confirmed',
            ['patient@example.com'],
            'Hello Patient,',
            ['Your appointment has been confirmed.'],
            summary='Your visit is scheduled.',
            highlight='204981',
            facts=[('Doctor', 'Dr. Sharma'), ('Time', '03 Apr 2026, 10:00 AM')],
            cta_label='Open Dashboard',
            cta_url='/dashboard/patient/',
        )

        self.assertTrue(sent)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.subject, 'Appointment Confirmed')
        self.assertIn('Open Dashboard', message.alternatives[0].content)
        self.assertIn('204981', message.alternatives[0].content)

    def test_build_email_html_contains_summary_and_facts(self):
        html = build_email_html(
            'Password reset OTP',
            'Hello User,',
            ['Do not share this code.'],
            summary='Use the secure code below.',
            highlight='123456',
            facts=[('Expiry', '10 minutes')],
        )
        self.assertIn('Use the secure code below.', html)
        self.assertIn('123456', html)
        self.assertIn('Expiry', html)


class PDFServiceTests(SimpleTestCase):
    def test_prescription_pdf_starts_with_pdf_signature(self):
        patient_user = SimpleNamespace(username='Raj Patel', email='raj@example.com', phone='+91-9000000001')
        doctor_user = SimpleNamespace(username='Dr. Mehta', email='doctor@example.com', phone='+91-9000000002')
        department = SimpleNamespace(name='Cardiology')
        doctor = SimpleNamespace(user=doctor_user, department=department, specialization='Cardiology')
        record = SimpleNamespace(diagnosis='Mild hypertension')
        items = [SimpleNamespace(medicine_name='Amlodipine', dosage='5 mg', frequency='Once daily', duration_days=7, instructions='After breakfast')]
        prescription = SimpleNamespace(id=5, patient=SimpleNamespace(user=patient_user), doctor=doctor, record=record, notes='Monitor BP daily.', issued_date=__import__('datetime').date(2026, 4, 2), medication_items=items)

        content = build_prescription_pdf({'name': 'ClinicOn CareSync', 'address': 'Sector 21, Gandhinagar'}, prescription)
        self.assertTrue(content.startswith(b'%PDF-1.4'))
        self.assertGreater(len(content), 800)

    def test_invoice_pdf_starts_with_pdf_signature(self):
        patient_user = SimpleNamespace(username='Raj Patel', email='raj@example.com', phone='+91-9000000001')
        doctor_user = SimpleNamespace(username='Dr. Mehta')
        department = SimpleNamespace(name='Cardiology')
        appointment = SimpleNamespace(doctor=SimpleNamespace(user=doctor_user, department=department), scheduled_at=__import__('datetime').datetime(2026, 4, 3, 10, 0), id=3)
        invoice = SimpleNamespace(id=12, patient=SimpleNamespace(user=patient_user), appointment=appointment, appointment_id=3, total_amount=1800, status='unpaid', created_at=__import__('datetime').datetime(2026, 4, 2, 11, 0))
        payments = [SimpleNamespace(amount=500, method='upi', reference_no='UPI123', paid_at=__import__('datetime').datetime(2026, 4, 2, 12, 15))]

        content = build_invoice_pdf({'name': 'ClinicOn CareSync', 'address': 'Sector 21, Gandhinagar'}, invoice, payments, 500, 1300)
        self.assertTrue(content.startswith(b'%PDF-1.4'))
        self.assertGreater(len(content), 800)


class SessionAuthenticationTests(SimpleTestCase):
    def test_session_auth_uses_logged_in_user(self):
        auth = ClinicOnSessionAuthentication()
        request = RequestFactory().get('/api/auth/me/')
        request.session = SessionStore()
        dummy_user = SimpleNamespace(id=9, role='patient')
        with patch('clinicon_caresync.api_auth.get_session_user', return_value=dummy_user):
            user, metadata = auth.authenticate(request)
        self.assertEqual(user.id, 9)
        self.assertEqual(metadata['type'], 'session')

    @override_settings(JWT_SECRET_KEY='unit-test-secret', JWT_ISSUER='clinicon-caresync', JWT_AUDIENCE='clinicon-caresync-api')
    def test_bearer_auth_rejects_invalid_header(self):
        auth = ClinicOnJWTAuthentication()
        request = RequestFactory().get('/api/auth/me/', HTTP_AUTHORIZATION='Token abc')
        with self.assertRaises(Exception):
            auth.authenticate(request)
