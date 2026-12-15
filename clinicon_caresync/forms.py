from datetime import date

from .schedule import parse_doctor_availability, validate_visit

from django import forms
from django.contrib.auth.hashers import make_password
from django.core.cache import cache
from django.db import DatabaseError
from django.utils import timezone

from apps.accounts.models import DoctorRegistrationRequest, SystemSetting, User
from apps.appointments.models import Appointment
from apps.departments.models import Department
from apps.doctors.models import Doctor
from apps.facilities.models import Room
from apps.patients.models import Patient
from apps.records.models import MedicalRecord

PROFILE_PLACEHOLDER_DOB = date(1900, 1, 1)
PROFILE_PLACEHOLDER_GENDER = 'Other'
PROFILE_PLACEHOLDER_BLOOD = 'N/A'
ACTIVE_BOOKING_STATUSES = ['pending', 'confirmed']

GENDER_CHOICES = [
    ('Male', 'Male'),
    ('Female', 'Female'),
    ('Other', 'Other'),
]

BLOOD_GROUP_CHOICES = [
    ('A+', 'A+'),
    ('A-', 'A-'),
    ('B+', 'B+'),
    ('B-', 'B-'),
    ('AB+', 'AB+'),
    ('AB-', 'AB-'),
    ('O+', 'O+'),
    ('O-', 'O-'),
]

PATIENT_BLOOD_GROUP_CHOICES = [(PROFILE_PLACEHOLDER_BLOOD, PROFILE_PLACEHOLDER_BLOOD)] + BLOOD_GROUP_CHOICES

ROOM_TYPE_CHOICES = [
    ('General Ward', 'General Ward'),
    ('Twin Sharing', 'Twin Sharing'),
    ('Deluxe', 'Deluxe'),
    ('ICU', 'ICU'),
    ('NICU', 'NICU'),
    ('PICU', 'PICU'),
    ('Emergency Observation', 'Emergency Observation'),
    ('Suite', 'Suite'),
    ('Isolation', 'Isolation'),
    ('Day Care', 'Day Care'),
]

NEW_ROOM_STATUS_CHOICES = [
    ('available', 'Available'),
    ('maintenance', 'Maintenance'),
]

SYSTEM_SETTING_DEFAULTS = {
    'hospital_name': 'ClinicOn CareSync',
    'hospital_tagline': 'Integrated Hospital Command Centre',
    'hospital_address': 'Sector 21, Gandhinagar, Gujarat',
    'support_email': 'care@cliniconcare.com',
    'support_phone': '+91-79-4000-1200',
    'emergency_phone': '+91-79-4000-1299',
    'appointment_slot_minutes': '30',
    'booking_lead_minutes': '30',
}

SYSTEM_SETTING_LABELS = {
    'hospital_name': 'Hospital Name',
    'hospital_tagline': 'Homepage Tagline',
    'hospital_address': 'Hospital Address',
    'support_email': 'Support Email',
    'support_phone': 'Support Phone',
    'emergency_phone': 'Emergency Phone',
    'appointment_slot_minutes': 'Appointment Slot Minutes',
    'booking_lead_minutes': 'Minimum Booking Lead Minutes',
}

SYSTEM_SETTINGS_CACHE_KEY = 'clinicon:system-settings:v1'


def normalize_phone(value, field_label='Phone number'):
    cleaned = ''.join(char for char in value if char.isdigit() or char == '+')
    digit_count = sum(char.isdigit() for char in cleaned)
    if digit_count < 10:
        raise forms.ValidationError(f'{field_label} must contain at least 10 digits.')
    return cleaned


def validate_password_strength(value, field_label='Password'):
    value = value.strip()
    if len(value) < 7:
        raise forms.ValidationError(f'{field_label} must be at least 7 characters long.')
    if ' ' in value:
        raise forms.ValidationError(f'{field_label} cannot contain spaces.')
    if not any(char.isalpha() for char in value) or not any(char.isdigit() for char in value):
        raise forms.ValidationError(f'{field_label} must include both letters and numbers.')
    return value


class StyledFormMixin:
    placeholders = {}

    def apply_placeholders(self):
        for field_name, placeholder in self.placeholders.items():
            field = self.fields.get(field_name)
            if field is not None:
                field.widget.attrs.setdefault('placeholder', placeholder)


def get_system_setting_value(setting_key, default=''):
    try:
        settings_map = cache.get(SYSTEM_SETTINGS_CACHE_KEY)
        if settings_map is None:
            settings_map = {item.setting_key: item.setting_value for item in SystemSetting.objects.all()}
            cache.set(SYSTEM_SETTINGS_CACHE_KEY, settings_map, 300)
    except DatabaseError:
        return default
    value = settings_map.get(setting_key, default)
    if value in (None, ''):
        return default
    return value


def get_system_setting_int(setting_key, default):
    raw_value = get_system_setting_value(setting_key, default)
    try:
        return int(raw_value)
    except (TypeError, ValueError):
        return default


class PortalLoginForm(StyledFormMixin, forms.Form):
    identifier = forms.CharField(max_length=120, widget=forms.TextInput(attrs={'autocomplete': 'username'}))
    password = forms.CharField(widget=forms.PasswordInput(attrs={'autocomplete': 'current-password'}))

    placeholders = {
        'identifier': 'Email or username',
        'password': 'Password',
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_placeholders()


class PatientRegistrationForm(StyledFormMixin, forms.Form):
    full_name = forms.CharField(max_length=50)
    email = forms.EmailField()
    phone = forms.CharField(max_length=20)
    password = forms.CharField(min_length=7, widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}))

    placeholders = {
        'full_name': 'Full name',
        'email': 'Email address',
        'phone': 'Mobile number',
        'password': 'Create password',
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_placeholders()

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('An account with this email already exists.')
        return email

    def clean_full_name(self):
        return ' '.join(self.cleaned_data['full_name'].split())

    def clean_phone(self):
        return normalize_phone(self.cleaned_data['phone'])

    def clean_password(self):
        return validate_password_strength(self.cleaned_data['password'])


class DoctorRegistrationRequestForm(StyledFormMixin, forms.Form):
    full_name = forms.CharField(max_length=50)
    email = forms.EmailField()
    phone = forms.CharField(max_length=20)
    password = forms.CharField(min_length=7, widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}))
    department = forms.ModelChoiceField(queryset=Department.objects.none(), empty_label='Choose department')
    specialization = forms.CharField(max_length=100)
    license_no = forms.CharField(max_length=50)
    years_experience = forms.IntegerField(min_value=1)
    consultation_fee = forms.IntegerField(min_value=100)
    availability = forms.CharField(max_length=120, validators=[parse_doctor_availability])
    bio = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 4}))

    placeholders = {
        'full_name': 'Doctor full name',
        'email': 'Doctor email',
        'phone': 'Mobile number',
        'password': 'Create password',
        'specialization': 'Primary specialization',
        'license_no': 'Medical license number',
        'availability': 'Example: Mon-Sat 09:00-17:00',
        'bio': 'Short professional summary',
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['department'].queryset = Department.objects.order_by('name')
        self.apply_placeholders()

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('An account with this email already exists.')
        if DoctorRegistrationRequest.objects.filter(email__iexact=email, status='pending').exists():
            raise forms.ValidationError('A pending request already exists for this email.')
        return email

    def clean_full_name(self):
        return ' '.join(self.cleaned_data['full_name'].split())

    def clean_phone(self):
        return normalize_phone(self.cleaned_data['phone'])

    def clean_password(self):
        return validate_password_strength(self.cleaned_data['password'])

    def clean_license_no(self):
        license_no = self.cleaned_data['license_no'].strip().upper()
        if Doctor.objects.filter(license_no__iexact=license_no).exists():
            raise forms.ValidationError('This license number is already in use.')
        if DoctorRegistrationRequest.objects.filter(license_no__iexact=license_no, status='pending').exists():
            raise forms.ValidationError('A pending request already exists for this license number.')
        return license_no

    def build_request_payload(self):
        cleaned_data = self.cleaned_data
        return {
            'full_name': cleaned_data['full_name'],
            'email': cleaned_data['email'],
            'phone': cleaned_data['phone'],
            'department_id': cleaned_data['department'].id,
            'specialization': cleaned_data['specialization'],
            'license_no': cleaned_data['license_no'],
            'years_experience': cleaned_data['years_experience'],
            'consultation_fee': cleaned_data['consultation_fee'],
            'availability': cleaned_data['availability'],
            'bio': cleaned_data['bio'],
            'password_hash': make_password(cleaned_data['password']),
            'status': 'pending',
            'admin_notes': '',
            'created_at': timezone.now(),
            'processed_at': None,
        }

class AppointmentBookingForm(StyledFormMixin, forms.Form):
    doctor = forms.ModelChoiceField(queryset=Doctor.objects.none(), empty_label='Choose consultant')
    scheduled_at = forms.DateTimeField(
        input_formats=['%Y-%m-%dT%H:%M'],
        widget=forms.DateTimeInput(attrs={'type': 'datetime-local'}),
    )
    reason = forms.CharField(widget=forms.Textarea(attrs={'rows': 4}), min_length=8)
    date_of_birth = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    gender = forms.ChoiceField(choices=GENDER_CHOICES)
    blood_group = forms.ChoiceField(choices=BLOOD_GROUP_CHOICES)
    address = forms.CharField(widget=forms.Textarea(attrs={'rows': 3}))
    emergency_contact_name = forms.CharField(max_length=100)
    emergency_contact_phone = forms.CharField(max_length=20)
    insurance_provider = forms.CharField(max_length=100, required=False)
    insurance_number = forms.CharField(max_length=50, required=False)

    placeholders = {
        'reason': 'Describe the reason for the appointment',
        'address': 'Current address',
        'emergency_contact_name': 'Emergency contact name',
        'emergency_contact_phone': 'Emergency contact phone',
        'insurance_provider': 'Insurance provider',
        'insurance_number': 'Insurance number',
    }

    def __init__(self, *args, **kwargs):
        doctor_queryset = kwargs.pop('doctor_queryset', None)
        patient_profile = kwargs.pop('patient_profile', None)
        super().__init__(*args, **kwargs)
        if doctor_queryset is None:
            doctor_queryset = Doctor.objects.select_related('user', 'department').order_by('department__name', 'user__username')
        self.fields['doctor'].queryset = doctor_queryset.filter(user__is_active=True, is_listed=True)
        self.fields['doctor'].label_from_instance = lambda obj: f"{obj.user.username} | {obj.department.name}"
        self.fields['doctor'].widget.attrs.setdefault('data-doctor-picker', 'true')
        self.fields['scheduled_at'].widget.attrs.setdefault('data-slot-target', 'true')
        self.apply_placeholders()

        if patient_profile is not None:
            if patient_profile.date_of_birth and patient_profile.date_of_birth != PROFILE_PLACEHOLDER_DOB:
                self.fields['date_of_birth'].initial = patient_profile.date_of_birth
            if patient_profile.gender in dict(GENDER_CHOICES):
                self.fields['gender'].initial = patient_profile.gender
            if patient_profile.blood_group in dict(BLOOD_GROUP_CHOICES):
                self.fields['blood_group'].initial = patient_profile.blood_group
            if patient_profile.address:
                self.fields['address'].initial = patient_profile.address
            if patient_profile.emergency_contact_name:
                self.fields['emergency_contact_name'].initial = patient_profile.emergency_contact_name
            if patient_profile.emergency_contact_phone:
                self.fields['emergency_contact_phone'].initial = patient_profile.emergency_contact_phone
            if patient_profile.insurance_provider:
                self.fields['insurance_provider'].initial = patient_profile.insurance_provider
            if patient_profile.insurance_number:
                self.fields['insurance_number'].initial = patient_profile.insurance_number

    def clean_scheduled_at(self):
        scheduled_at = self.cleaned_data['scheduled_at']
        lead_minutes = get_system_setting_int('booking_lead_minutes', 30)
        slot_minutes = max(5, get_system_setting_int('appointment_slot_minutes', 30))
        doctor = self.cleaned_data.get('doctor')
        if doctor:
            validate_visit(doctor, scheduled_at, slot_minutes, lead_minutes)
        return scheduled_at

    def clean_date_of_birth(self):
        date_of_birth = self.cleaned_data['date_of_birth']
        if date_of_birth >= timezone.localdate():
            raise forms.ValidationError('Date of birth must be in the past.')
        return date_of_birth

    def clean_emergency_contact_phone(self):
        return normalize_phone(self.cleaned_data['emergency_contact_phone'], 'Emergency contact number')

    def clean(self):
        cleaned_data = super().clean()
        doctor = cleaned_data.get('doctor')
        scheduled_at = cleaned_data.get('scheduled_at')
        if doctor and scheduled_at and Appointment.objects.filter(
            doctor=doctor,
            scheduled_at=scheduled_at,
            status__in=ACTIVE_BOOKING_STATUSES,
        ).exists():
            self.add_error('scheduled_at', 'This time slot is no longer available for the selected doctor.')
        return cleaned_data


class AdminDoctorAccountForm(StyledFormMixin, forms.Form):
    full_name = forms.CharField(max_length=50)
    email = forms.EmailField()
    phone = forms.CharField(max_length=20)
    password = forms.CharField(min_length=7, widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}))
    department = forms.ModelChoiceField(queryset=Department.objects.none(), empty_label='Choose department')
    specialization = forms.CharField(max_length=100)
    license_no = forms.CharField(max_length=50)
    years_experience = forms.IntegerField(min_value=1)
    consultation_fee = forms.IntegerField(min_value=100)
    availability = forms.CharField(max_length=120, validators=[parse_doctor_availability])
    bio = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 4}))

    placeholders = {
        'full_name': 'Doctor display name',
        'email': 'Doctor login email',
        'phone': 'Doctor contact number',
        'password': 'Temporary login password',
        'specialization': 'Primary specialization',
        'license_no': 'Medical license number',
        'availability': 'Example: Mon-Sat 09:00-17:00',
        'bio': 'Short profile summary for the directory',
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['department'].queryset = Department.objects.order_by('name')
        self.apply_placeholders()

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('An account with this email already exists.')
        return email

    def clean_full_name(self):
        return ' '.join(self.cleaned_data['full_name'].split())

    def clean_phone(self):
        return normalize_phone(self.cleaned_data['phone'])

    def clean_password(self):
        return validate_password_strength(self.cleaned_data['password'])

    def clean_license_no(self):
        license_no = self.cleaned_data['license_no'].strip().upper()
        if Doctor.objects.filter(license_no__iexact=license_no).exists():
            raise forms.ValidationError('This license number already exists.')
        return license_no


class AdminDepartmentForm(StyledFormMixin, forms.Form):
    name = forms.CharField(max_length=100)
    description = forms.CharField(widget=forms.Textarea(attrs={'rows': 4}))

    placeholders = {
        'name': 'Department or centre name',
        'description': 'Short operational description for hospital and patient pages',
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_placeholders()

    def clean_name(self):
        name = ' '.join(self.cleaned_data['name'].split())
        if Department.objects.filter(name__iexact=name).exists():
            raise forms.ValidationError('This department already exists.')
        return name


class AdminRoomForm(StyledFormMixin, forms.Form):
    room_number = forms.CharField(max_length=10)
    room_type = forms.ChoiceField(choices=ROOM_TYPE_CHOICES)
    status = forms.ChoiceField(choices=NEW_ROOM_STATUS_CHOICES)
    daily_rate = forms.IntegerField(min_value=500)

    placeholders = {
        'room_number': 'Example: A-301',
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_placeholders()

    def clean_room_number(self):
        room_number = self.cleaned_data['room_number'].strip().upper()
        if Room.objects.filter(room_number__iexact=room_number).exists():
            raise forms.ValidationError('This room number already exists.')
        return room_number

class AdminDoctorProfileForm(StyledFormMixin, forms.Form):
    full_name = forms.CharField(max_length=50)
    email = forms.EmailField()
    phone = forms.CharField(max_length=20)
    department = forms.ModelChoiceField(queryset=Department.objects.none(), empty_label=None)
    specialization = forms.CharField(max_length=100)
    license_no = forms.CharField(max_length=50)
    years_experience = forms.IntegerField(min_value=1)
    consultation_fee = forms.IntegerField(min_value=100)
    availability = forms.CharField(max_length=120, validators=[parse_doctor_availability])
    bio = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 4}))
    is_active = forms.BooleanField(required=False)

    placeholders = {
        'full_name': 'Doctor display name',
        'email': 'Doctor login email',
        'phone': 'Doctor contact number',
        'specialization': 'Primary specialization',
        'license_no': 'Medical license number',
        'availability': 'Example: Mon-Sat 09:00-17:00',
        'bio': 'Short profile summary for the directory',
    }

    def __init__(self, *args, **kwargs):
        self.instance = kwargs.pop('instance')
        super().__init__(*args, **kwargs)
        self.fields['department'].queryset = Department.objects.order_by('name')
        self.apply_placeholders()
        self.fields['is_active'].initial = self.instance.user.is_active

        if not self.is_bound:
            self.initial.update({
                'full_name': self.instance.user.username,
                'email': self.instance.user.email,
                'phone': self.instance.user.phone,
                'department': self.instance.department,
                'specialization': self.instance.specialization,
                'license_no': self.instance.license_no,
                'years_experience': self.instance.years_experience,
                'consultation_fee': self.instance.consultation_fee,
                'availability': self.instance.availability,
                'bio': self.instance.bio,
            })

    def clean_full_name(self):
        full_name = ' '.join(self.cleaned_data['full_name'].split())
        if User.objects.filter(username__iexact=full_name).exclude(id=self.instance.user_id).exists():
            raise forms.ValidationError('Another user already uses this name.')
        return full_name

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exclude(id=self.instance.user_id).exists():
            raise forms.ValidationError('An account with this email already exists.')
        return email

    def clean_phone(self):
        return normalize_phone(self.cleaned_data['phone'])

    def clean_license_no(self):
        license_no = self.cleaned_data['license_no'].strip().upper()
        if Doctor.objects.filter(license_no__iexact=license_no).exclude(id=self.instance.id).exists():
            raise forms.ValidationError('This license number already exists.')
        return license_no

    def save(self):
        self.instance.user.username = self.cleaned_data['full_name']
        self.instance.user.email = self.cleaned_data['email']
        self.instance.user.phone = self.cleaned_data['phone']
        self.instance.user.is_active = self.cleaned_data['is_active']
        self.instance.user.save(update_fields=['username', 'email', 'phone', 'is_active'])

        self.instance.department = self.cleaned_data['department']
        self.instance.specialization = self.cleaned_data['specialization']
        self.instance.license_no = self.cleaned_data['license_no']
        self.instance.years_experience = self.cleaned_data['years_experience']
        self.instance.consultation_fee = self.cleaned_data['consultation_fee']
        self.instance.availability = self.cleaned_data['availability']
        self.instance.bio = self.cleaned_data['bio']
        self.instance.save(update_fields=['department', 'specialization', 'license_no', 'years_experience', 'consultation_fee', 'availability', 'bio'])
        return self.instance


class AdminPatientProfileForm(StyledFormMixin, forms.Form):
    full_name = forms.CharField(max_length=50)
    email = forms.EmailField()
    phone = forms.CharField(max_length=20)
    gender = forms.ChoiceField(choices=GENDER_CHOICES)
    date_of_birth = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    blood_group = forms.ChoiceField(choices=PATIENT_BLOOD_GROUP_CHOICES)
    address = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 3}))
    emergency_contact_name = forms.CharField(required=False, max_length=100)
    emergency_contact_phone = forms.CharField(required=False, max_length=20)
    insurance_provider = forms.CharField(required=False, max_length=100)
    insurance_number = forms.CharField(required=False, max_length=50)
    is_active = forms.BooleanField(required=False)

    placeholders = {
        'full_name': 'Patient full name',
        'email': 'Patient email',
        'phone': 'Patient phone number',
        'address': 'Current residential address',
        'emergency_contact_name': 'Emergency contact full name',
        'emergency_contact_phone': 'Emergency contact number',
        'insurance_provider': 'Insurance provider',
        'insurance_number': 'Insurance policy number',
    }

    def __init__(self, *args, **kwargs):
        self.instance = kwargs.pop('instance')
        super().__init__(*args, **kwargs)
        self.apply_placeholders()
        self.fields['is_active'].initial = self.instance.user.is_active

        if not self.is_bound:
            initial_dob = self.instance.date_of_birth
            if initial_dob == PROFILE_PLACEHOLDER_DOB:
                initial_dob = None
            self.initial.update({
                'full_name': self.instance.user.username,
                'email': self.instance.user.email,
                'phone': self.instance.user.phone,
                'gender': self.instance.gender if self.instance.gender in dict(GENDER_CHOICES) else PROFILE_PLACEHOLDER_GENDER,
                'date_of_birth': initial_dob,
                'blood_group': self.instance.blood_group if self.instance.blood_group in dict(PATIENT_BLOOD_GROUP_CHOICES) else PROFILE_PLACEHOLDER_BLOOD,
                'address': self.instance.address,
                'emergency_contact_name': self.instance.emergency_contact_name,
                'emergency_contact_phone': self.instance.emergency_contact_phone,
                'insurance_provider': self.instance.insurance_provider,
                'insurance_number': self.instance.insurance_number,
            })

    def clean_full_name(self):
        full_name = ' '.join(self.cleaned_data['full_name'].split())
        if User.objects.filter(username__iexact=full_name).exclude(id=self.instance.user_id).exists():
            raise forms.ValidationError('Another user already uses this name.')
        return full_name

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exclude(id=self.instance.user_id).exists():
            raise forms.ValidationError('An account with this email already exists.')
        return email

    def clean_phone(self):
        return normalize_phone(self.cleaned_data['phone'])

    def clean_date_of_birth(self):
        date_of_birth = self.cleaned_data.get('date_of_birth')
        if not date_of_birth:
            return PROFILE_PLACEHOLDER_DOB
        if date_of_birth >= timezone.localdate():
            raise forms.ValidationError('Date of birth must be in the past.')
        return date_of_birth

    def clean_emergency_contact_phone(self):
        value = self.cleaned_data.get('emergency_contact_phone', '').strip()
        if not value:
            return ''
        return normalize_phone(value, 'Emergency contact number')

    def save(self):
        self.instance.user.username = self.cleaned_data['full_name']
        self.instance.user.email = self.cleaned_data['email']
        self.instance.user.phone = self.cleaned_data['phone']
        self.instance.user.is_active = self.cleaned_data['is_active']
        self.instance.user.save(update_fields=['username', 'email', 'phone', 'is_active'])

        self.instance.gender = self.cleaned_data['gender']
        self.instance.date_of_birth = self.cleaned_data['date_of_birth']
        self.instance.blood_group = self.cleaned_data['blood_group']
        self.instance.address = self.cleaned_data['address']
        self.instance.emergency_contact_name = self.cleaned_data['emergency_contact_name']
        self.instance.emergency_contact_phone = self.cleaned_data['emergency_contact_phone']
        self.instance.insurance_provider = self.cleaned_data['insurance_provider']
        self.instance.insurance_number = self.cleaned_data['insurance_number']
        self.instance.save(update_fields=['gender', 'date_of_birth', 'blood_group', 'address', 'emergency_contact_name', 'emergency_contact_phone', 'insurance_provider', 'insurance_number'])
        return self.instance

class SystemSettingsForm(StyledFormMixin, forms.Form):
    hospital_name = forms.CharField(max_length=80)
    hospital_tagline = forms.CharField(max_length=120)
    hospital_address = forms.CharField(widget=forms.Textarea(attrs={'rows': 3}))
    support_email = forms.EmailField()
    support_phone = forms.CharField(max_length=20)
    emergency_phone = forms.CharField(max_length=20)
    appointment_slot_minutes = forms.IntegerField(min_value=10, max_value=120)
    booking_lead_minutes = forms.IntegerField(min_value=10, max_value=720)

    placeholders = {
        'hospital_name': 'Hospital name',
        'hospital_tagline': 'Homepage tagline',
        'hospital_address': 'Hospital address',
        'support_email': 'Support email',
        'support_phone': 'Support phone',
        'emergency_phone': 'Emergency phone',
    }

    def __init__(self, *args, **kwargs):
        settings_map = kwargs.pop('settings_map', None)
        super().__init__(*args, **kwargs)
        self.apply_placeholders()
        if not self.is_bound:
            values = dict(SYSTEM_SETTING_DEFAULTS)
            if settings_map:
                values.update(settings_map)
            self.initial.update({
                'hospital_name': values['hospital_name'],
                'hospital_tagline': values['hospital_tagline'],
                'hospital_address': values['hospital_address'],
                'support_email': values['support_email'],
                'support_phone': values['support_phone'],
                'emergency_phone': values['emergency_phone'],
                'appointment_slot_minutes': values['appointment_slot_minutes'],
                'booking_lead_minutes': values['booking_lead_minutes'],
            })

    def clean_support_phone(self):
        return normalize_phone(self.cleaned_data['support_phone'], 'Support phone')

    def clean_emergency_phone(self):
        return normalize_phone(self.cleaned_data['emergency_phone'], 'Emergency phone')

    def save(self):
        now = timezone.now()
        for key, default_value in SYSTEM_SETTING_DEFAULTS.items():
            SystemSetting.objects.update_or_create(
                setting_key=key,
                defaults={
                    'setting_label': SYSTEM_SETTING_LABELS[key],
                    'setting_value': str(self.cleaned_data.get(key, default_value)).strip(),
                    'updated_at': now,
                },
            )
        cache.delete(SYSTEM_SETTINGS_CACHE_KEY)


class DoctorSelfProfileForm(StyledFormMixin, forms.Form):
    email = forms.EmailField()
    phone = forms.CharField(max_length=20)
    availability = forms.CharField(max_length=120, validators=[parse_doctor_availability])
    bio = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 4}))

    placeholders = {
        'email': 'Professional email',
        'phone': 'Contact number',
        'availability': 'Example: Mon-Sat 09:00-17:00',
        'bio': 'Professional summary',
    }

    def __init__(self, *args, **kwargs):
        self.instance = kwargs.pop('instance')
        super().__init__(*args, **kwargs)
        self.apply_placeholders()
        if not self.is_bound:
            self.initial.update({
                'email': self.instance.user.email,
                'phone': self.instance.user.phone,
                'availability': self.instance.availability,
                'bio': self.instance.bio,
            })

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exclude(id=self.instance.user_id).exists():
            raise forms.ValidationError('An account with this email already exists.')
        return email

    def clean_phone(self):
        phone = self.cleaned_data['phone']
        # Permit an unchanged, masked contact when editing other profile fields.
        if phone == self.instance.user.phone and 'X' in phone:
            return phone
        return normalize_phone(phone)

    def save(self):
        self.instance.user.email = self.cleaned_data['email']
        self.instance.user.phone = self.cleaned_data['phone']
        self.instance.user.save(update_fields=['email', 'phone'])
        self.instance.availability = self.cleaned_data['availability']
        self.instance.bio = self.cleaned_data['bio']
        self.instance.save(update_fields=['availability', 'bio'])
        return self.instance


class PatientSelfProfileForm(StyledFormMixin, forms.Form):
    full_name = forms.CharField(max_length=50)
    email = forms.EmailField()
    phone = forms.CharField(max_length=20)
    gender = forms.ChoiceField(choices=GENDER_CHOICES)
    date_of_birth = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    blood_group = forms.ChoiceField(choices=PATIENT_BLOOD_GROUP_CHOICES)
    address = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 3}))
    emergency_contact_name = forms.CharField(required=False, max_length=100)
    emergency_contact_phone = forms.CharField(required=False, max_length=20)
    insurance_provider = forms.CharField(required=False, max_length=100)
    insurance_number = forms.CharField(required=False, max_length=50)

    placeholders = {
        'full_name': 'Full name',
        'email': 'Email address',
        'phone': 'Phone number',
        'address': 'Current address',
        'emergency_contact_name': 'Emergency contact name',
        'emergency_contact_phone': 'Emergency contact phone',
        'insurance_provider': 'Insurance provider',
        'insurance_number': 'Insurance number',
    }

    def __init__(self, *args, **kwargs):
        self.instance = kwargs.pop('instance')
        super().__init__(*args, **kwargs)
        self.apply_placeholders()
        if not self.is_bound:
            initial_dob = self.instance.date_of_birth
            if initial_dob == PROFILE_PLACEHOLDER_DOB:
                initial_dob = None
            self.initial.update({
                'full_name': self.instance.user.username,
                'email': self.instance.user.email,
                'phone': self.instance.user.phone,
                'gender': self.instance.gender if self.instance.gender in dict(GENDER_CHOICES) else PROFILE_PLACEHOLDER_GENDER,
                'date_of_birth': initial_dob,
                'blood_group': self.instance.blood_group if self.instance.blood_group in dict(PATIENT_BLOOD_GROUP_CHOICES) else PROFILE_PLACEHOLDER_BLOOD,
                'address': self.instance.address,
                'emergency_contact_name': self.instance.emergency_contact_name,
                'emergency_contact_phone': self.instance.emergency_contact_phone,
                'insurance_provider': self.instance.insurance_provider,
                'insurance_number': self.instance.insurance_number,
            })

    def clean_full_name(self):
        full_name = ' '.join(self.cleaned_data['full_name'].split())
        if User.objects.filter(username__iexact=full_name).exclude(id=self.instance.user_id).exists():
            raise forms.ValidationError('Another user already uses this name.')
        return full_name

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exclude(id=self.instance.user_id).exists():
            raise forms.ValidationError('An account with this email already exists.')
        return email

    def clean_phone(self):
        phone = self.cleaned_data['phone']
        if phone == self.instance.user.phone and 'X' in phone:
            return phone
        return normalize_phone(phone)

    def clean_date_of_birth(self):
        date_of_birth = self.cleaned_data.get('date_of_birth')
        if not date_of_birth:
            return PROFILE_PLACEHOLDER_DOB
        if date_of_birth >= timezone.localdate():
            raise forms.ValidationError('Date of birth must be in the past.')
        return date_of_birth

    def clean_emergency_contact_phone(self):
        value = self.cleaned_data.get('emergency_contact_phone', '').strip()
        if not value:
            return ''
        if value == self.instance.emergency_contact_phone and 'X' in value:
            return value
        return normalize_phone(value, 'Emergency contact number')

    def save(self):
        self.instance.user.username = self.cleaned_data['full_name']
        self.instance.user.email = self.cleaned_data['email']
        self.instance.user.phone = self.cleaned_data['phone']
        self.instance.user.save(update_fields=['username', 'email', 'phone'])
        self.instance.gender = self.cleaned_data['gender']
        self.instance.date_of_birth = self.cleaned_data['date_of_birth']
        self.instance.blood_group = self.cleaned_data['blood_group']
        self.instance.address = self.cleaned_data['address']
        self.instance.emergency_contact_name = self.cleaned_data['emergency_contact_name']
        self.instance.emergency_contact_phone = self.cleaned_data['emergency_contact_phone']
        self.instance.insurance_provider = self.cleaned_data['insurance_provider']
        self.instance.insurance_number = self.cleaned_data['insurance_number']
        self.instance.save(update_fields=['gender', 'date_of_birth', 'blood_group', 'address', 'emergency_contact_name', 'emergency_contact_phone', 'insurance_provider', 'insurance_number'])
        return self.instance

class DoctorRecordForm(StyledFormMixin, forms.Form):
    patient = forms.ModelChoiceField(queryset=Patient.objects.none(), empty_label='Choose patient')
    appointment = forms.ModelChoiceField(queryset=Appointment.objects.none(), required=False, empty_label='Optional linked appointment')
    diagnosis = forms.CharField(max_length=200)
    symptoms = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 3}))
    notes = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 4}))
    report_file = forms.FileField(required=False)

    placeholders = {
        'diagnosis': 'Primary diagnosis or clinical impression',
    }

    def __init__(self, doctor_profile, *args, **kwargs):
        super().__init__(*args, **kwargs)
        patient_queryset = Patient.objects.select_related('user').filter(
            appointment__doctor=doctor_profile,
            appointment__status__in=['confirmed', 'completed'],
        ).distinct().order_by('user__username')
        appointment_queryset = Appointment.objects.select_related('patient__user').filter(
            doctor=doctor_profile,
            status__in=['confirmed', 'completed'],
        ).order_by('-scheduled_at')
        self.fields['patient'].queryset = patient_queryset
        self.fields['appointment'].queryset = appointment_queryset
        self.fields['patient'].label_from_instance = lambda obj: f"{obj.user.username} | {obj.user.phone}"
        self.fields['appointment'].label_from_instance = lambda obj: f"#{obj.id} | {obj.patient.user.username} | {timezone.localtime(obj.scheduled_at).strftime('%d %b %Y %I:%M %p')}"
        self.apply_placeholders()

    def clean_report_file(self):
        report_file = self.cleaned_data.get('report_file')
        if not report_file:
            return report_file
        file_name = report_file.name.lower()
        allowed_extensions = ('.pdf', '.png', '.jpg', '.jpeg', '.webp')
        if not file_name.endswith(allowed_extensions):
            raise forms.ValidationError('Upload a PDF or image file only.')
        if report_file.size > 8 * 1024 * 1024:
            raise forms.ValidationError('Upload a report file smaller than 8 MB.')
        return report_file

    def clean(self):
        cleaned_data = super().clean()
        patient = cleaned_data.get('patient')
        appointment = cleaned_data.get('appointment')
        if appointment and patient and appointment.patient_id != patient.id:
            raise forms.ValidationError('The selected appointment does not belong to this patient.')
        return cleaned_data


class DoctorPrescriptionForm(StyledFormMixin, forms.Form):
    record = forms.ModelChoiceField(queryset=MedicalRecord.objects.none(), empty_label='Choose medical record')
    issued_date = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    notes = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 3}))
    medicine_name = forms.CharField(max_length=100)
    dosage = forms.CharField(max_length=50)
    frequency = forms.CharField(max_length=50)
    duration_days = forms.IntegerField(min_value=1)
    instructions = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 3}))

    placeholders = {
        'medicine_name': 'Medicine name',
        'dosage': 'Example: 5 mg',
        'frequency': 'Example: Twice daily after meals',
        'instructions': 'Optional instructions',
    }

    def __init__(self, doctor_profile, *args, **kwargs):
        super().__init__(*args, **kwargs)
        record_queryset = MedicalRecord.objects.select_related('patient__user').filter(doctor=doctor_profile).order_by('-created_at')
        self.fields['record'].queryset = record_queryset
        self.fields['record'].label_from_instance = lambda obj: f"Record #{obj.id} | {obj.patient.user.username} | {obj.diagnosis}"
        self.fields['issued_date'].initial = timezone.localdate()
        self.apply_placeholders()

    def clean_issued_date(self):
        issued_date = self.cleaned_data['issued_date']
        if issued_date > timezone.localdate():
            raise forms.ValidationError('Issued date cannot be in the future.')
        return issued_date

class ForgotPasswordRequestForm(StyledFormMixin, forms.Form):
    email = forms.EmailField()

    placeholders = {
        'email': 'Registered email address',
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_placeholders()

    def clean_email(self):
        return self.cleaned_data['email'].strip().lower()


class PasswordResetOTPForm(StyledFormMixin, forms.Form):
    email = forms.EmailField(widget=forms.HiddenInput())
    otp = forms.CharField(max_length=6, min_length=6)
    new_password = forms.CharField(min_length=7, widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}))
    confirm_password = forms.CharField(min_length=7, widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}))

    placeholders = {
        'otp': '6-digit OTP',
        'new_password': 'New password',
        'confirm_password': 'Confirm new password',
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_placeholders()

    def clean_email(self):
        return self.cleaned_data['email'].strip().lower()

    def clean_otp(self):
        otp = ''.join(ch for ch in self.cleaned_data['otp'] if ch.isdigit())
        if len(otp) != 6:
            raise forms.ValidationError('Enter a valid 6-digit OTP.')
        return otp

    def clean_new_password(self):
        return validate_password_strength(self.cleaned_data['new_password'], 'New password')

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('new_password') != cleaned_data.get('confirm_password'):
            self.add_error('confirm_password', 'Passwords do not match.')
        return cleaned_data
