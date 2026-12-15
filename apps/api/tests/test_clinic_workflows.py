from datetime import date, timedelta
from unittest.mock import patch

from django.conf import settings
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import PasswordResetOTP, SystemSetting, User
from apps.appointments.models import Appointment
from apps.billing.models import Invoice, Payment
from apps.departments.models import Department
from apps.doctors.models import Doctor
from apps.facilities.models import Admission, Room
from apps.patients.models import Patient
from apps.prescriptions.models import Prescription
from apps.records.models import MedicalRecord
from clinicon_caresync.forms import DoctorRecordForm
from clinicon_caresync.services.appointment_service import (
    AppointmentServiceError, book_patient_appointment, transition_appointment_status,
)
from clinicon_caresync.views import build_doctor_slot_calendar, issue_password_reset_otp


@override_settings(SECURE_SSL_REDIRECT=False)
class ClinicWorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        def account(role):
            return User.objects.create(
                username=role, role=role, email=f'{role}@example.org', created_at=timezone.now()
            )

        cls.doctor = Doctor.objects.create(
            user=account('doctor'), department=Department.objects.create(name='General'),
            license_no='TEST', specialization='General', years_experience=5,
            consultation_fee=500, availability='Mon-Sun 09:00-17:00',
        )
        cls.patient = Patient.objects.create(
            user=account('patient'), gender='Other', date_of_birth=date(1990, 1, 1), blood_group='A+'
        )
        SystemSetting.objects.create(
            setting_key='appointment_slot_minutes', setting_value='45',
            setting_label='Slot minutes', updated_at=timezone.now(),
        )

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.start = (timezone.localtime() + timedelta(days=2)).replace(
            hour=10, minute=30, second=0, microsecond=0
        )

    def sign_in(self, user):
        session = self.client.session
        session['app_user_id'] = user.pk
        session.save()
        self.client.cookies[settings.SESSION_COOKIE_NAME] = session.session_key

    def book(self, when):
        return book_patient_appointment(self.patient, self.doctor, when, 'Test appointment')

    def test_calendar_and_booking_agree(self):
        profile = {'appointment_slot_minutes': 45, 'booking_lead_minutes': 30}
        slots = build_doctor_slot_calendar(self.doctor, profile, 3)[2]['slots']
        self.assertIn(self.start.strftime('%Y-%m-%dT%H:%M'), [s['value'] for s in slots])
        self.assertTrue(slots[-1]['value'].endswith('15:45'))
        self.book(self.start)
        with self.assertRaises(AppointmentServiceError):
            self.book(self.start)
        self.book(self.start + timedelta(minutes=45))

    def test_unlisted_times_rejected(self):
        for hour, minute in [(2, 0), (10, 0), (16, 30)]:
            with self.subTest(hour=hour), self.assertRaises(AppointmentServiceError):
                self.book(self.start.replace(hour=hour, minute=minute))
        self.doctor.availability = 'Mon 09:00-17:00' if self.start.weekday() else 'Tue 09:00-17:00'
        self.doctor.save()
        with self.assertRaises(AppointmentServiceError):
            self.book(self.start)

    def test_inactive_doctor(self):
        User.objects.filter(pk=self.doctor.user_id).update(is_active=False)
        self.assertEqual(self.client.get('/doctors/').context['result_count'], 0)
        self.assertFalse(self.client.get(f'/appointments/?doctor={self.doctor.pk}').context['slot_calendar'])
        self.assertEqual(self.client.get(f'/api/doctors/{self.doctor.pk}/availability/').status_code, 404)
        with self.assertRaises(AppointmentServiceError):
            self.book(self.start)

    def test_stale_status_cannot_overwrite_completed_visit(self):
        visit = self.book(self.start)
        transition_appointment_status(visit, 'confirmed')
        stale = Appointment.objects.get(pk=visit.pk)
        transition_appointment_status(visit, 'completed', invoice_amount=500)
        with self.assertRaises(AppointmentServiceError):
            transition_appointment_status(stale, 'cancelled')
        visit.refresh_from_db()
        self.assertEqual(visit.status, 'completed')
        self.assertEqual(Invoice.objects.get(appointment=visit).total_amount, 500)

    def test_patient_and_doctor_pages(self):
        for day in range(10):
            self.book(self.start + timedelta(days=day))
        self.sign_in(self.patient.user)
        first = self.client.get('/dashboard/patient/')
        second = self.client.get('/dashboard/patient/?visit_page=2')
        self.assertEqual(first.context['upcoming_appointments'][0], first.context['next_appointment'])
        self.assertEqual(len(second.context['upcoming_appointments']), 2)
        self.assertContains(second, '?visit_page=1#patient-appointments')
        self.sign_in(self.doctor.user)
        queue = self.client.get('/dashboard/doctor/?pending_page=2')
        self.assertEqual(len(queue.context['pending_requests']), 2)
        self.assertContains(queue, '?pending_page=1#doctor-queue')

    @patch('django.core.mail.EmailMultiAlternatives.send', side_effect=[0, 1])
    def test_failed_otp_can_be_retried(self, send):
        self.assertFalse(issue_password_reset_otp(self.patient.user)[0])
        self.assertTrue(issue_password_reset_otp(self.patient.user)[0])
        self.assertEqual(PasswordResetOTP.objects.filter(used_at__isnull=True).count(), 1)

    def sign_in_admin(self):
        self.sign_in(User.objects.create(
            username='Test admin', email='admin@example.org', role='admin', created_at=timezone.now()
        ))

    def test_duplicate_patient_profile_returns_field_errors(self):
        self.sign_in(self.patient.user)
        response = self.client.patch('/api/patients/me/', {
            'full_name': '  DOCTOR  ', 'insurance_provider': 'Should not be saved',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('full_name', response.json())
        self.patient.refresh_from_db()
        self.assertFalse(self.patient.insurance_provider)
        self.sign_in_admin()
        url = f'/api/patients/{self.patient.pk}/'
        response = self.client.patch(url, {
            'email': self.patient.user.email, 'full_name': self.patient.user.username,
        }, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        response = self.client.patch(url, {'email': 'admin@example.org'}, content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('email', response.json())

    @timezone.override('Asia/Kolkata')
    def test_clinical_selector_uses_local_visit_time(self):
        visit = self.book(self.start)
        transition_appointment_status(visit, 'confirmed')
        field = DoctorRecordForm(self.doctor).fields['appointment']
        label = field.label_from_instance(field.queryset.get(pk=visit.pk))
        self.assertIn(timezone.localtime(visit.scheduled_at).strftime('%d %b %Y %I:%M %p'), label)

    def test_occupied_requires_admission(self):
        self.sign_in_admin()
        data = {
            'action': 'create_room', 'room-room_number': 'TEST-1', 'room-room_type': 'General Ward',
            'room-daily_rate': 700, 'room-status': 'occupied',
        }
        response = self.client.post('/dashboard/admin/', data)
        self.assertIn('status', response.context['room_form'].errors)
        self.assertFalse(Room.objects.exists())
        data['room-status'] = 'available'
        self.assertEqual(self.client.post('/dashboard/admin/', data).status_code, 302)
        self.assertEqual(Room.objects.get().status, 'available')

    def test_room_status_agrees_in_admin_and_api_and_stays_off_visit_guide(self):
        room = Room.objects.create(room_number='A', room_type='ICU', status='available', daily_rate=1000)
        Room.objects.create(room_number='B', room_type='ICU', status='occupied', daily_rate=1000)
        Admission.objects.create(patient=self.patient, doctor=self.doctor, room=room,
                                 admitted_at=timezone.now(), status='admitted')
        self.sign_in_admin()
        admin = self.client.get('/dashboard/admin/')
        self.assertEqual(admin.context['occupancy_rate'], 50)
        self.assertContains(admin, 'No active admission')
        statuses = [item['status'] for item in self.client.get('/api/rooms/').json()]
        self.assertEqual(statuses, ['occupied', 'unavailable'])
        page = self.client.get('/facilities/')
        self.assertContains(page, '<h1>Plan your visit</h1>')
        self.assertNotContains(page, 'data-state=')
        self.assertNotIn('room_types', page.context)
        self.assertNotIn('rooms', page.context)

    def test_admin_lists_reach_all_rows(self):
        self.sign_in_admin()
        now = timezone.now()
        for i in range(11):
            visit = self.book(self.start + timedelta(days=i))
            invoice = Invoice.objects.create(patient=self.patient, appointment=visit, total_amount=500,
                                             status='partial', created_at=now)
            Payment.objects.create(invoice=invoice, amount=100, paid_at=now,
                                   method='cash', reference_no=f'TEST-{i}')
            room = Room.objects.create(room_number=f'B{i}', room_type='ICU', status='occupied', daily_rate=900)
            Admission.objects.create(patient=self.patient, doctor=self.doctor, room=room,
                                     admitted_at=now, status='admitted')
            record = MedicalRecord.objects.create(patient=self.patient, doctor=self.doctor,
                                                  appointment=visit, diagnosis='Test', created_at=now)
            Prescription.objects.create(patient=self.patient, doctor=self.doctor, record=record,
                                        issued_date=timezone.localdate())
        for url, tables in [
            ('/dashboard/admin/', {
                'open_invoices': 'invoice', 'recent_payments': 'payment', 'room_roster': 'room',
                'active_admissions': 'admission', 'recent_records': 'record', 'recent_prescriptions': 'rx',
            }),
            (f'/dashboard/admin/patients/{self.patient.pk}/', {
                'patient_invoices_admin': 'invoice', 'patient_records_admin': 'record',
                'patient_appointments': 'visit', 'patient_prescriptions_admin': 'rx',
                'patient_admissions_admin': 'admission',
            }),
            (f'/dashboard/admin/doctors/{self.doctor.pk}/', {
                'doctor_records_admin': 'record', 'doctor_appointments_admin': 'visit',
                'doctor_prescriptions_admin': 'rx', 'doctor_admissions_admin': 'admission',
            }),
        ]:
            first = self.client.get(url)
            second = self.client.get(url, {key + '_page': 2 for key in tables.values()})
            for rows, key in tables.items():
                with self.subTest(table=rows):
                    link = first.context[key + '_pages']['next_url']
                    self.assertContains(first, link)
                    self.assertContains(first, 'id="' + link.split('#')[1] + '"')
                    a = [item.pk for item in first.context[rows]]
                    b = [item.pk for item in second.context[rows]]
                    self.assertEqual(len(set(a+b)), 11)
                    self.assertEqual(len(a+b), 11)
