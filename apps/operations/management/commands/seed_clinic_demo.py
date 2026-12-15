"""Only for isolated ClinicOn demonstrations. Never copy production records here."""
from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

from django.apps import apps
from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from apps.accounts.models import DoctorRegistrationRequest, LoginEvent, PasswordResetOTP, SystemSetting, User
from apps.appointments.models import Appointment
from apps.billing.models import Invoice, Payment
from apps.departments.models import Department
from apps.doctors.models import Doctor
from apps.facilities.models import Admission, Room
from apps.operations.models import (
    Activity, BloodUnit, EmergencyCase, LabOrder, MedicineLot, Notice,
    NursingTask, StockMovement, Ticket, Trip, Vehicle,
)
from apps.patients.models import Patient
from apps.prescriptions.models import Prescription, PrescriptionItem
from apps.records.models import MedicalRecord, RecordAttachment


CLINICS = [
    ('General Medicine', 'Nandita Vyas', 'Routine health reviews and follow-up visits.', 'Annual health review'),
    ('Cardiology', 'Rohan Mehta', 'Heart health assessments and cardiac follow-up.', 'Cardiology review'),
    ('Dermatology', 'Ira Kapadia', 'Consultations for skin, hair and nail conditions.', 'Skin assessment'),
    ('Neurology', 'Dev Shah', 'Neurological assessment and outpatient reviews.', 'Neurology follow-up'),
    ('Orthopedics', 'Leena Rao', 'Joint, bone and mobility consultations.', 'Mobility review'),
]
NAMES = (
    'Riya Shah', 'Karan Patel', 'Meera Joshi', 'Arjun Rao', 'Tanvi Desai',
    'Vihaan Iyer', 'Kavya Jain', 'Nikhil Kapoor', 'Nisha Sen', 'Kabir Das',
    'Avni Gupta', 'Manav Verma', 'Diya Nair', 'Ishaan Roy', 'Ananya Bose',
    'Aarav Shah', 'Aditi Kulkarni', 'Yash Pandey', 'Tara Mehta', 'Neil Dutta',
)
AREAS = ('Satellite', 'Maninagar', 'Navrangpura', 'Vastrapur', 'Paldi')


def account(role, name, number, now):
    return User.objects.create(
        username=name, role=role, email=f'{role}{number}@example.invalid',
        password_hash=make_password(None), created_at=now - timedelta(days=90),
    )


def populate(folder):
    now = timezone.localtime()
    today = now.date()
    staff = account('staff', 'Sana Joshi', 1, now)
    SystemSetting.objects.create(setting_key='hospital_name', setting_label='Hospital name',
                                 setting_value='ClinicOn CareSync (Demonstration)', updated_at=now)
    doctors = []
    for i, (name, clinician, description, _) in enumerate(CLINICS, 1):
        department = Department.objects.create(name=name, description=description)
        doctor = Doctor.objects.create(
            user=account('doctor', clinician, i, now), department=department,
            license_no=f'SIM-GJ-{7100+i}', specialization=name, years_experience=6+i,
            consultation_fee=500+100*i, availability='Mon-Sat 09:00-17:00', bio=description,
        )
        doctors.append(doctor)
        DoctorRegistrationRequest.objects.create(
            full_name=clinician, email=doctor.user.email, phone=f'00000100{i:02}',
            department_id=department.pk, specialization=name, license_no=doctor.license_no,
            years_experience=doctor.years_experience, consultation_fee=doctor.consultation_fee,
            availability=doctor.availability, bio=description, password_hash=make_password(None),
            status='approved', created_at=now-timedelta(days=95), processed_at=doctor.user.created_at,
            admin_notes='Simulated onboarding',
        )

    for index, name in enumerate(NAMES):
        n = index + 1
        k = index % len(doctors)
        doctor = doctors[k]
        reason = CLINICS[k][3]
        area = AREAS[(index // 2) % len(AREAS)]
        user = account('patient', name, n, now)
        patient = Patient.objects.create(
            user=user, gender='Female' if index % 2 == 0 else 'Male',
            date_of_birth=date(1965+2*n, index % 12+1, n), address=f'{area}, Ahmedabad',
            blood_group=('A+', 'B+', 'O+', 'AB+', 'A-', 'O-')[index % 6],
            emergency_contact_name=NAMES[(index+7) % len(NAMES)],
            emergency_contact_phone=f'00000200{n:02}', insurance_provider='Riverbend Mutual (simulation)',
            insurance_number=f'SIM-INS-{8900+n}',
        )
        # Fictional history only. No usable credentials, codes or real client addresses.
        reset = now-timedelta(days=60)
        PasswordResetOTP.objects.create(user=user, code_hash=make_password(None), created_at=reset,
                                        expires_at=reset+timedelta(minutes=10), used_at=reset+timedelta(minutes=2))
        LoginEvent.objects.create(user=user, event_type='login', ip_address=f'192.0.2.{n}',
                                  created_at=reset+timedelta(minutes=3))
        start = now.replace(hour=9+index//5, minute=0, second=0, microsecond=0)
        before, after = start-timedelta(days=7+index//5), start+timedelta(days=1+index//5)
        if before.weekday() == 6:
            before -= timedelta(days=1)
        if after.weekday() == 6:
            after += timedelta(days=1)
        visit = Appointment.objects.create(
            patient=patient, doctor=doctor, scheduled_at=before, reason=reason,
            created_at=before-timedelta(days=3), status='completed',
        )
        follow = Appointment.objects.create(
            patient=patient, doctor=doctor, scheduled_at=after, reason='Review of previous visit',
            created_at=now, status=('confirmed', 'pending', 'confirmed', 'cancelled')[index % 4],
        )
        Notice.objects.create(sender=staff, recipient=user, subject='Appointment update',
                              body=f'Your {doctor.specialization} appointment is {follow.status}.',
                              due=now, reminder_for=follow if follow.status == 'confirmed' else None)
        Ticket.objects.create(created_by=staff, patient=patient, doctor=doctor, appointment=visit,
                              day=before.date(), number=n, status='completed')
        record = MedicalRecord.objects.create(
            patient=patient, doctor=doctor, appointment=visit, diagnosis=reason, symptoms='Routine review',
            notes='Fictional encounter for workflow demonstration.', created_at=before+timedelta(minutes=15),
        )
        file = folder / f'visit-{n:02}.txt'
        file.write_text(f'Simulation only - not a clinical document.\nVisit {n} | {before.date()} | {reason}\n',
                        encoding='utf-8')
        RecordAttachment.objects.create(record=record, file_path=file.relative_to(settings.MEDIA_ROOT).as_posix(),
                                        file_name=file.name, uploaded_at=record.created_at)
        rx = Prescription.objects.create(patient=patient, doctor=doctor, record=record, issued_date=before.date(),
                                         notes='Simulation only. Not for dispensing.')
        medicine = ('Simurel', 'Novaris', 'Velorin', 'Oralyn', 'Seravin')[k] + ' (simulated)'
        item = PrescriptionItem.objects.create(prescription=rx, medicine_name=medicine, dosage='Simulation',
                                                frequency='Not applicable', duration_days=1,
                                                instructions='Training record only')
        lot = MedicineLot.objects.create(created_by=staff, medicine=medicine, batch=f'SIM-{210+n}',
                                         expiry=today+timedelta(days=90+n), quantity=10+n)
        StockMovement.objects.create(created_by=staff, lot=lot, delta=11+n, reason='Opening stock')
        StockMovement.objects.create(created_by=staff, lot=lot, item=item, delta=-1, reason='Simulated dispense')
        fee = doctor.consultation_fee
        partial = n % 3 == 0
        invoice = Invoice.objects.create(appointment=visit, patient=patient, total_amount=fee,
                                         status='partial' if partial else 'paid', created_at=record.created_at)
        Payment.objects.create(invoice=invoice, amount=fee//2 if partial else fee, method=('Cash', 'UPI')[n % 2],
                               paid_at=before+timedelta(minutes=30), reference_no=f'SIM-TXN-{1200+n}')
        active = n % 4 == 0
        room = Room.objects.create(room_number=f'{2+index//10}{n:02}', room_type=('Private', 'General')[n % 2],
                                   daily_rate=1800 if n % 2 == 0 else 1000,
                                   status='occupied' if active else 'available')
        Admission.objects.create(room=room, patient=patient, doctor=doctor, admitted_at=before+timedelta(hours=1),
                                 reason='Observation', status='admitted' if active else 'discharged',
                                 discharged_at=None if active else before+timedelta(days=1))
        LabOrder.objects.create(created_by=staff, patient=patient, doctor=doctor,
                                service=('Blood count', 'Lipid panel', 'Urinalysis')[n % 3],
                                reference=f'SIM-LAB-{n:03}', status='requested' if active else 'reported')
        BloodUnit.objects.create(created_by=staff, code=f'SIM-BU-{n:03}', group=patient.blood_group,
                                 component='Red cells', expiry=today+timedelta(days=n+2),
                                 patient=patient if active else None, status='reserved' if active else 'available')
        EmergencyCase.objects.create(created_by=staff, patient=patient, doctor=doctor, priority=str(n % 3+1),
                                     notes='Simulated arrival at reception', status='attending' if active else 'closed',
                                     outcome='' if active else 'Visit closed')
        NursingTask.objects.create(created_by=staff, patient=patient, assignee=staff, task='Update ward handover',
                                   due=now+timedelta(hours=2) if active else before+timedelta(hours=4),
                                   status='assigned' if active else 'completed')
        vehicle = Vehicle.objects.create(created_by=staff, registration=f'SIM-GJ-01-{2400+n}',
                                         crew=f'Unit {n:02}', contact=f'00000300{n:02}',
                                         status='busy' if active else 'available')
        trip = Trip.objects.create(created_by=staff, vehicle=vehicle, patient=patient,
                                   pickup='Hospital entrance', destination=area,
                                   status='dispatched' if active else 'completed')
        Activity.objects.create(area='ambulance', entry_id=trip.pk, actor=staff, event=f'Trip {trip.status}')


class Command(BaseCommand):
    help = 'Preview or create synthetic data in a dedicated empty demonstration database.'
    requires_migrations_checks = True

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        models = [model for model in apps.get_models() if model.__module__.startswith('apps.')]
        if not options['apply']:
            self.stdout.write(f'Preview only. {len(NAMES)} fictional patients, {len(CLINICS)} doctors, '
                              f'{len(models)} application tables. No changes.')
            return
        if not getattr(settings, 'ISOLATED_CLINIC_DEMO', False):
            raise CommandError('Use clinicon_caresync.settings_demo with a dedicated empty database.')
        folder = Path(settings.MEDIA_ROOT) / 'record_uploads' / uuid4().hex
        try:
            with transaction.atomic():
                if any(model.objects.exists() for model in models):
                    raise CommandError('Clinic data already exists. Nothing was changed.')
                folder.mkdir(parents=True)
                populate(folder)
                connection.check_constraints()
                counts = {model._meta.db_table: model.objects.count() for model in models}
                if not all(counts.values()):
                    raise CommandError('Missing sample data. Rolling back.')
        except Exception:
            if folder.is_dir():
                for file in folder.glob('visit-*.txt'):
                    file.unlink()
                folder.rmdir()
            raise
        for table, count in counts.items():
            self.stdout.write(f'{table}: {count}')
        self.stdout.write(f'{sum(counts.values())} rows in {len(counts)} tables.')
