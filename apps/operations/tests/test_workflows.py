from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.departments.models import Department
from apps.doctors.models import Doctor
from apps.patients.models import Patient
from apps.prescriptions.models import Prescription, PrescriptionItem
from apps.records.models import MedicalRecord
from clinicon_caresync.services.appointment_service import transition_appointment_status
from ..catalog import AREAS
from ..models import (Activity, BloodUnit, EmergencyCase, LabOrder, MedicineLot, Notice,
                     NursingTask, StockMovement, Ticket, Trip, Vehicle)


@override_settings(SECURE_SSL_REDIRECT=False)
class OperationsTests(TestCase):
    base = '/dashboard/operations/'

    @classmethod
    def setUpTestData(cls):
        def account(name, role):
            return User.objects.create(username=name, email=name+'@example.org', role=role, created_at=timezone.now())
        cls.admin = account('account', 'admin')
        cls.staff = account('team', 'staff')
        cls.doctor = Doctor.objects.create(user=account('clinician', 'doctor'), department=Department.objects.create(
            name='General'), license_no='DEMO', specialization='General', years_experience=3, consultation_fee=500)
        cls.patient = Patient.objects.create(user=account('visitor', 'patient'), date_of_birth='1994-05-02',
                                             gender='Other', blood_group='A+')
        cls.visit = Appointment.objects.create(patient=cls.patient, doctor=cls.doctor, status='pending',
                                                created_at=timezone.now(), scheduled_at=timezone.now())
        cls.future = timezone.localdate() + timedelta(days=30)

    def login(self, user):
        session = self.client.session
        session['app_user_id'] = user.pk
        session.save()
        self.client.cookies[settings.SESSION_COOKIE_NAME] = session.session_key

    def setUp(self):
        cache.clear()
        self.login(self.admin)

    def submit(self, area, action='create', expected=302, tab='main', **data):
        r = self.client.post(self.base+area+'/?tab='+tab, dict(action=action, **data))
        self.assertEqual(r.status_code, expected, str(r.context.get('problem')) if r.context else area)
        return r

    def step(self, area, obj, move, **extra):
        self.submit(area, 'step', id=obj.pk, previous=getattr(obj, 'status', ''), move=move, **extra)
        obj.refresh_from_db()

    def test_clinician_today_is_not_future_schedule(self):
        self.login(self.doctor.user)
        self.visit.status = 'confirmed'
        self.visit.save(update_fields=['status'])
        Appointment.objects.create(patient=self.patient, doctor=self.doctor, status='confirmed',
                                   created_at=timezone.now(), scheduled_at=timezone.now()+timedelta(days=3))
        res = self.client.get('/dashboard/doctor/')
        self.assertContains(res, 'clinical.css')
        self.assertEqual(res.context['day_total'], 1)
        self.assertEqual(res.context['queue_count'], 2)
        self.assertEqual(res.context['patient_total'], 1)
        self.assertEqual(res.context['day_visits'][0].pk, self.visit.pk)
        self.assertContains(res, 'data-pane', count=7)

    def test_clinician_chart_links(self):
        self.login(self.doctor.user)
        self.visit.status = 'completed'
        self.visit.save(update_fields=['status'])
        record = MedicalRecord.objects.create(doctor=self.doctor, patient=self.patient, appointment=self.visit,
                                              diagnosis='Example', created_at=timezone.now())
        res = self.client.get('/dashboard/doctor/', {'visit': self.visit.pk, 'care_patient': self.patient.pk,
                                                    'chart_record': record.pk})
        form = res.context['record_form']
        self.assertEqual(form.initial['appointment'], self.visit.pk)
        self.assertEqual(form.initial['patient'], self.patient.pk)
        self.assertEqual(res.context['prescription_form'].initial['record'], record.pk)
        self.assertEqual(len(res.context['doctor_records']), 1)

    def test_clinician_chart_isolation(self):
        self.login(self.doctor.user)
        second = User.objects.create(username='second', role='doctor', email='other@example.org',
                                     created_at=timezone.now())
        other = Doctor.objects.create(user=second, department=self.doctor.department, specialization='Other',
                                      license_no='ABC', years_experience=5, consultation_fee=600)
        person = Patient.objects.create(user=User.objects.create(username='another', role='patient',
                                        email='another@example.org', created_at=timezone.now()),
                                        gender='Other', date_of_birth='1990-01-01', blood_group='B+')
        visit = Appointment.objects.create(patient=person, doctor=other, status='completed',
                                           created_at=timezone.now(), scheduled_at=timezone.now())
        chart = MedicalRecord.objects.create(doctor=other, patient=person, appointment=visit,
                                             diagnosis='Private', created_at=timezone.now())
        for field, value in [('visit', visit.pk), ('care_patient', person.pk), ('chart_record', chart.pk)]:
            self.assertEqual(self.client.get('/dashboard/doctor/', {field: value}).status_code, 404)
        self.assertNotContains(self.client.get('/dashboard/doctor/'), 'another@example.org')
        Appointment.objects.create(patient=person, doctor=self.doctor, status='confirmed',
                                   created_at=timezone.now(), scheduled_at=timezone.now()+timedelta(days=1))
        res = self.client.post(f'/dashboard/doctor/?care_patient={self.patient.pk}', {
            'action': 'record', 'record-patient': person.pk, 'record-diagnosis': 'Wrong chart'})
        self.assertIn('patient', res.context['record_form'].errors)
        self.assertFalse(MedicalRecord.objects.filter(doctor=self.doctor).exists())

    def test_doctor_profile_preserves_unchanged_masked_phone(self):
        user = self.doctor.user
        user.phone = '+91 9XXXX X1234'
        user.save(update_fields=['phone'])
        self.login(user)
        data = {'action': 'update_profile', 'profile-phone': user.phone, 'profile-email': user.email,
                'profile-availability': 'Mon-Sat 08:30-15:30', 'profile-bio': 'Updated profile'}
        response = self.client.post('/dashboard/doctor/', data)
        self.assertRedirects(response, '/dashboard/doctor/#doctor-profile', fetch_redirect_response=False)
        self.doctor.refresh_from_db()
        self.assertEqual(self.doctor.bio, 'Updated profile')
        data['profile-phone'] = 'XX'
        response = self.client.post('/dashboard/doctor/', data)
        self.assertIn('phone', response.context['profile_form'].errors)

    def test_patient_overview_and_filters(self):
        from apps.billing.models import Invoice, Payment
        self.login(self.patient.user)
        bill = Invoice.objects.create(patient=self.patient, appointment=self.visit, total_amount=800,
                                      created_at=timezone.now(), status='partial')
        Payment.objects.create(invoice=bill, amount=250, method='Card', paid_at=timezone.now())
        Ticket.objects.create(number=1, doctor=self.doctor, patient=self.patient, created_by=self.staff)
        dashboard = self.client.get('/dashboard/patient/?bill_state=open&visit_status=confirmed')
        self.assertEqual(dashboard.context['patient_due'], 550)
        self.assertEqual(dashboard.context['patient_invoices'][0].balance, 550)
        self.assertEqual(dashboard.context['my_tokens'].count(), 1)
        self.assertEqual(len(dashboard.context['upcoming_appointments']), 0)
        self.assertContains(dashboard, 'id="patient-team"')
        self.assertContains(dashboard, 'my-care.css')
        pending = self.client.get('/dashboard/patient/?visit_status=pending')
        self.assertEqual(pending.context['upcoming_appointments'][0], self.visit)

    def test_public_recovery_routes(self):
        self.client.get('/logout/')
        for debug in (True, False):
            with self.subTest(debug=debug), self.settings(DEBUG=debug):
                missing = self.client.get('/no-such-clinic-page/')
                self.assertContains(missing, 'Page not found', status_code=404)
                self.assertContains(missing, 'Back to home', status_code=404)
                self.assertNotContains(missing, 'URLconf', status_code=404)
                api = self.client.get('/api/no-such-endpoint/')
                self.assertEqual(api.status_code, 404)
                self.assertEqual(api.json()['detail'], 'Not found.')
                self.assertRedirects(self.client.get('/departments'), '/departments/', status_code=301)
        self.login(self.admin)
        self.assertContains(self.client.get('/dashboard/missing/'), 'Open my dashboard', status_code=404)

    def test_public_pages_keep_internal_navigation_and_activity_private(self):
        self.client.get('/logout/')
        self.assertRedirects(self.client.get('/modules/'), '/')
        for path in ['/login', '/admin/login', '/doctor/login', '/staff/login']:
            self.assertEqual(self.client.get(path).status_code, 200)
        for path in ['/', '/facilities/', '/departments/', '/doctors/', '/appointments/',
                     '/appointments/?auth=register', '/login', '/password-reset/',
                     f'/appointments/?doctor={self.doctor.pk}', '/missing-path/']:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 404 if path == '/missing-path/' else 200)
                for private in ['/admin/login', '/staff/login', '/doctor/login', '/doctor-join/',
                                '/modules/', 'Active admissions', 'Discharged cases',
                                'Appointments today', '+91-79-4000-1200']:
                    self.assertFalse(private.encode() in response.content, private)

    def test_public_search(self):
        self.client.get('/logout/')
        self.assertContains(self.client.get('/'), 'id="care-query"')
        self.assertContains(self.client.get('/doctors/?q=General'), self.doctor.user.username)
        self.assertContains(self.client.get('/doctors/?q=MissingSpecialty'), 'No matching doctors')

    def test_admin_invoice_balances(self):
        from apps.billing.models import Invoice, Payment
        bill = Invoice.objects.create(patient=self.patient, appointment=self.visit, total_amount=1200,
                                      created_at=timezone.now(), status='partial')
        for amount in (200, 350):
            Payment.objects.create(invoice=bill, amount=amount, paid_at=timezone.now(), method='Cash')
        dashboard = self.client.get('/dashboard/admin/')
        self.assertEqual(dashboard.context['outstanding'], 650)
        self.assertEqual(list(dashboard.context['open_invoices'])[0].balance, 650)
        patient = self.client.get(f'/dashboard/admin/patients/{self.patient.pk}/')
        self.assertEqual(list(patient.context['patient_invoices_admin'])[0].balance, 650)

    def test_admin_room_filter(self):
        from apps.facilities.models import Room, Admission
        for number in ('A01', 'A02'):
            room = Room.objects.create(room_number=number, room_type='Suite', status='available', daily_rate=950)
        Admission.objects.create(patient=self.patient, doctor=self.doctor, room=room,
                                 admitted_at=timezone.now(), status='admitted')
        for state, expected in [('occupied', ['A02']), ('available', ['A01']), ('other', ['A01', 'A02'])]:
            response = self.client.get('/dashboard/admin/', {'room_state': state})
            self.assertEqual([r.room_number for r in response.context['room_roster']], expected)
            self.assertEqual(response.context['rooms_free'], 1)

    def test_admin_queue_and_directory(self):
        for number, state in enumerate(('waiting', 'completed'), 1):
            Ticket.objects.create(number=number, patient=self.patient, doctor=self.doctor,
                                  status=state, created_by=self.staff)
        response = self.client.get('/dashboard/admin/', {'patient_search': 'absent'})
        self.assertEqual(response.context['waiting_now'], 1)
        self.assertEqual([t.number for t in response.context['desk_queue']], [1])
        self.assertFalse(response.context['patient_directory'])
        self.assertContains(response, 'administration.css')
        self.login(self.patient.user)
        self.assertRedirects(self.client.get('/dashboard/admin/'), '/dashboard/patient/', fetch_redirect_response=False)

    def test_areas_and_permissions(self):
        for area in AREAS:
            self.assertEqual(self.client.get(self.base+area+'/').status_code, 200)
        self.login(self.patient.user)
        for area in set(AREAS) - {'notifications', 'reception'}:
            self.assertEqual(self.client.get(self.base+area+'/').status_code, 404)
        self.submit('reception', expected=404)
        self.submit('notifications', expected=404)

    def test_queue_and_reminder(self):
        transition_appointment_status(self.visit, 'confirmed')
        self.assertTrue(Notice.objects.filter(reminder_for=self.visit).exists())
        self.submit('reception', appointment=self.visit.pk)
        self.submit('reception', appointment=self.visit.pk, expected=200)
        ticket = Ticket.objects.get()
        self.assertEqual(ticket.number, 1)
        self.step('reception', ticket, 'called')
        self.login(self.patient.user)
        self.step('reception', ticket, 'serving', expected=200)
        self.assertEqual(ticket.status, 'called')
        self.login(self.doctor.user)
        self.step('reception', ticket, 'serving')
        transition_appointment_status(self.visit, 'completed', invoice_amount=500)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, 'completed')
        self.assertFalse(Notice.objects.filter(reminder_for=self.visit).exists())

    def test_notification_privacy_and_schedule(self):
        self.submit('notifications', recipient=self.patient.user_id, subject='Appointment', body='Please check in')
        self.submit('notifications', recipient=self.patient.user_id, subject='Later', body='Future delivery test 9127',
                    due=(timezone.localtime()+timedelta(days=1)).strftime('%Y-%m-%dT%H:%M'))
        note = Notice.objects.get(subject='Appointment')
        self.assertNotContains(self.client.get(self.base+'notifications/'), 'Please check in')
        self.login(self.patient.user)
        inbox = self.client.get(self.base+'notifications/')
        self.assertContains(inbox, 'Please check in')
        self.assertNotContains(inbox, 'Future delivery test 9127')
        self.step('notifications', note, 'read')
        self.assertIsNotNone(note.read_at)

    def test_stock_ledger(self):
        record = MedicalRecord.objects.create(patient=self.patient, doctor=self.doctor, created_at=timezone.now())
        rx = Prescription.objects.create(record=record, patient=self.patient, doctor=self.doctor, issued_date=timezone.localdate())
        item = PrescriptionItem.objects.create(prescription=rx, medicine_name='Sample', duration_days=1)
        self.submit('pharmacy', medicine='Sample', batch='A1', expiry=self.future, quantity=5, reorder_at=3)
        lot = MedicineLot.objects.get()
        data = dict(lot=lot.pk, item=item.pk, direction='issue', reason='Test')
        self.submit('pharmacy', 'stock', quantity=6, expected=200, **data)
        self.submit('pharmacy', 'stock', quantity=2, **data)
        self.submit('pharmacy', 'stock', quantity=2, expected=200, **data)
        lot.refresh_from_db()
        self.assertEqual(lot.quantity, 3)
        self.assertEqual(StockMovement.objects.count(), 2)
        self.assertContains(self.client.get(self.base+'pharmacy/?tab=history'), 'Dispensed')

    def test_lab_handover(self):
        self.login(self.doctor.user)
        self.submit('laboratory', patient=self.patient.pk, doctor=self.doctor.pk, service='Sample order')
        order = LabOrder.objects.get()
        self.login(self.staff)
        self.step('laboratory', order, 'accepted')
        self.step('laboratory', order, 'reported', expected=200)
        self.step('laboratory', order, 'reported', detail='REPORT-001')
        self.assertEqual(order.reference, 'REPORT-001')

    def test_blood_register(self):
        data = {'code':'U001', 'group':'B+', 'component':'Plasma'}
        self.submit('blood-bank', expiry=timezone.localdate()-timedelta(days=1), expected=200, **data)
        self.submit('blood-bank', expiry=self.future, **data)
        unit = BloodUnit.objects.get()
        self.step('blood-bank', unit, 'issued', expected=200)
        self.step('blood-bank', unit, 'reserved', detail=self.patient.pk)
        self.step('blood-bank', unit, 'issued')
        self.assertEqual(unit.patient, self.patient)
        self.assertEqual(unit.status, 'issued')

    def test_emergency(self):
        self.submit('emergency', identifier='Arrival 3', doctor=self.doctor.pk, priority='2', notes='Test')
        case = EmergencyCase.objects.get()
        self.login(self.doctor.user)
        self.step('emergency', case, 'attending')
        self.step('emergency', case, 'closed', detail='Handover recorded')
        self.assertEqual(case.status, 'closed')

    def test_nursing(self):
        self.submit('nursing', patient=self.patient.pk, assignee=self.staff.pk, task='Test task',
                    due=(timezone.localtime()+timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M'))
        task = NursingTask.objects.get()
        self.login(self.staff)
        self.step('nursing', task, 'started')
        self.step('nursing', task, 'completed', detail='Done')
        self.assertEqual(task.handover, 'Done')
        self.assertFalse(Notice.objects.filter(subject='Nursing task due').exists())

    def test_vehicle_exclusivity(self):
        self.submit('ambulance', registration='GJ 001', crew='Team one', contact='9999999999')
        vehicle = Vehicle.objects.get()
        data = dict(vehicle=vehicle.pk, pickup='Main', destination='Annex')
        self.submit('ambulance', 'dispatch', **data)
        self.submit('ambulance', 'dispatch', expected=200, **data)
        trip = Trip.objects.get()
        self.step('ambulance', trip, 'transporting')
        self.step('ambulance', trip, 'completed')
        vehicle.refresh_from_db()
        self.assertEqual(vehicle.status, 'available')
        self.assertEqual(Activity.objects.filter(area='ambulance').count(), 4)

    def test_reports(self):
        url = self.base+'reports/'
        today = timezone.localdate()
        r = self.client.get(url, dict(start=today, end=today, export='csv'))
        self.assertEqual(r.status_code, 200)
        self.assertIn(f'{today},1,0', r.content.decode())
        r = self.client.get(url, dict(start=today+timedelta(days=1), end=today, export='csv'))
        self.assertContains(r, 'chronological')



@override_settings(SECURE_SSL_REDIRECT=False)
class BootstrapTests(TestCase):
    def test_first_admin_and_portal_login(self):
        from io import StringIO
        from secrets import token_hex
        from unittest.mock import patch
        from django.core.management import call_command, CommandError
        cache.clear()
        email = 'first@example.org'
        password = token_hex(12) + 'a1'
        with patch('builtins.input', side_effect=['Administrator', email]), patch(
                'apps.operations.management.commands.create_clinic_admin.getpass', return_value=password):
            call_command('create_clinic_admin', stdout=StringIO())
            with self.assertRaises(CommandError):
                call_command('create_clinic_admin', stdout=StringIO())
        self.client.post('/admin/login', {
            'action': 'login', 'login-identifier': email, 'login-password': password,
        })
        self.assertEqual(self.client.session.get('app_user_id'), User.objects.get(email=email).pk)
        self.assertRedirects(self.client.get('/dashboard/operations/'), '/dashboard/operations/reception/')
