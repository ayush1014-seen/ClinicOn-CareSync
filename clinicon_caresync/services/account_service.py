from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.doctors.models import Doctor
from apps.patients.models import Patient

PROFILE_PLACEHOLDER_GENDER = 'Other'
PROFILE_PLACEHOLDER_BLOOD = 'N/A'
PROFILE_PLACEHOLDER_DOB = timezone.datetime(1900, 1, 1).date()


def build_unique_username(base_name):
    compact_name = ' '.join((base_name or '').split())[:50] or 'Patient'
    candidate = compact_name
    suffix = 2
    while User.objects.filter(username__iexact=candidate).exists():
        base_limit = max(1, 48 - len(str(suffix)))
        candidate = f"{compact_name[:base_limit]} {suffix}"
        suffix += 1
    return candidate


@transaction.atomic
def create_patient_account(cleaned_data):
    created_at = timezone.now()
    user = User.objects.create(
        username=build_unique_username(cleaned_data['full_name']),
        email=cleaned_data['email'],
        phone=cleaned_data['phone'],
        role='patient',
        password_hash=make_password(cleaned_data['password']),
        is_active=True,
        created_at=created_at,
    )
    patient = Patient.objects.create(
        user=user,
        gender=PROFILE_PLACEHOLDER_GENDER,
        date_of_birth=PROFILE_PLACEHOLDER_DOB,
        blood_group=PROFILE_PLACEHOLDER_BLOOD,
        address='',
        emergency_contact_name='',
        emergency_contact_phone='',
        insurance_provider='',
        insurance_number='',
    )
    return user, patient


@transaction.atomic
def create_doctor_account(cleaned_data):
    created_at = timezone.now()
    user = User.objects.create(
        username=build_unique_username(cleaned_data['full_name']),
        email=cleaned_data['email'],
        phone=cleaned_data['phone'],
        role='doctor',
        password_hash=make_password(cleaned_data['password']),
        is_active=True,
        created_at=created_at,
    )
    doctor = Doctor.objects.create(
        user=user,
        department=cleaned_data['department'],
        license_no=cleaned_data['license_no'],
        specialization=cleaned_data['specialization'],
        years_experience=cleaned_data['years_experience'],
        bio=cleaned_data['bio'],
        consultation_fee=cleaned_data['consultation_fee'],
        availability=cleaned_data['availability'],
    )
    return user, doctor


def update_patient_intake(patient_profile, cleaned_data):
    patient_profile.date_of_birth = cleaned_data['date_of_birth']
    patient_profile.gender = cleaned_data['gender']
    patient_profile.blood_group = cleaned_data['blood_group']
    patient_profile.address = cleaned_data['address']
    patient_profile.emergency_contact_name = cleaned_data['emergency_contact_name']
    patient_profile.emergency_contact_phone = cleaned_data['emergency_contact_phone']
    patient_profile.insurance_provider = cleaned_data.get('insurance_provider', '')
    patient_profile.insurance_number = cleaned_data.get('insurance_number', '')
    patient_profile.save(
        update_fields=[
            'date_of_birth',
            'gender',
            'blood_group',
            'address',
            'emergency_contact_name',
            'emergency_contact_phone',
            'insurance_provider',
            'insurance_number',
        ]
    )
    return patient_profile
