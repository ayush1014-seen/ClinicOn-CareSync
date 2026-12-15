from django.contrib.auth.hashers import make_password
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.billing.models import Invoice, Payment
from apps.departments.models import Department
from apps.doctors.models import Doctor
from apps.patients.models import Patient
from apps.prescriptions.models import Prescription, PrescriptionItem
from apps.records.models import MedicalRecord, RecordAttachment
from clinicon_caresync.forms import normalize_phone, validate_password_strength
from clinicon_caresync.services.account_service import create_patient_account, update_patient_intake
from clinicon_caresync.services.appointment_service import AppointmentServiceError, book_patient_appointment


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'phone', 'role', 'is_active']


class DepartmentSerializer(serializers.ModelSerializer):
    doctor_count = serializers.SerializerMethodField()

    class Meta:
        model = Department
        fields = ['id', 'name', 'description', 'doctor_count']

    def get_doctor_count(self, obj):
        return Doctor.objects.filter(department=obj, user__is_active=True, is_listed=True).count()


class DoctorSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)
    department = DepartmentSerializer(read_only=True)

    class Meta:
        model = Doctor
        fields = [
            'id',
            'user',
            'department',
            'license_no',
            'specialization',
            'years_experience',
            'bio',
            'consultation_fee',
            'availability',
        ]


class PatientSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)

    class Meta:
        model = Patient
        fields = [
            'id',
            'user',
            'gender',
            'date_of_birth',
            'blood_group',
            'address',
            'emergency_contact_name',
            'emergency_contact_phone',
            'insurance_provider',
            'insurance_number',
        ]


class PatientProfileUpdateSerializer(serializers.Serializer):
    full_name = serializers.CharField(required=False, max_length=50)
    email = serializers.EmailField(required=False)
    phone = serializers.CharField(required=False, max_length=20)
    gender = serializers.CharField(required=False, max_length=10)
    date_of_birth = serializers.DateField(required=False)
    blood_group = serializers.CharField(required=False, max_length=5)
    address = serializers.CharField(required=False, allow_blank=True)
    emergency_contact_name = serializers.CharField(required=False, allow_blank=True, max_length=100)
    emergency_contact_phone = serializers.CharField(required=False, allow_blank=True, max_length=20)
    insurance_provider = serializers.CharField(required=False, allow_blank=True, max_length=100)
    insurance_number = serializers.CharField(required=False, allow_blank=True, max_length=50)

    def validate_phone(self, value):
        return normalize_phone(value)

    def validate_emergency_contact_phone(self, value):
        if not value:
            return value
        return normalize_phone(value, 'Emergency contact number')

    def validate_date_of_birth(self, value):
        if value >= timezone.localdate():
            raise serializers.ValidationError('Date of birth must be in the past.')
        return value

    def validate_full_name(self, value):
        name = ' '.join(value.split())
        if User.objects.filter(username__iexact=name).exclude(pk=self.instance.user_id).exists():
            raise serializers.ValidationError('Another account already uses this name.')
        return name

    def validate_email(self, value):
        if User.objects.filter(email__iexact=value).exclude(pk=self.instance.user_id).exists():
            raise serializers.ValidationError('Another account already uses this email address.')
        return value.lower()

    @transaction.atomic
    def update(self, instance, validated_data):
        user = instance.user
        changes = {'full_name': 'username', 'email': 'email', 'phone': 'phone'}
        fields = []
        for key, attr in changes.items():
            if key in validated_data:
                setattr(user, attr, validated_data[key])
                fields.append(attr)
        if fields:
            try:
                with transaction.atomic():
                    user.save(update_fields=fields)
            except IntegrityError:
                # A concurrent profile update may have reserved the value after validation.
                for key in ('full_name', 'email'):
                    if key in validated_data:
                        self.run_validation({key: validated_data[key]})
                raise

        for field in [
            'gender',
            'date_of_birth',
            'blood_group',
            'address',
            'emergency_contact_name',
            'emergency_contact_phone',
            'insurance_provider',
            'insurance_number',
        ]:
            if field in validated_data:
                setattr(instance, field, validated_data[field])
        instance.save()
        return instance


class LoginSerializer(serializers.Serializer):
    identifier = serializers.CharField(max_length=120)
    password = serializers.CharField(max_length=128)


class RegisterSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=50)
    email = serializers.EmailField()
    phone = serializers.CharField(max_length=20)
    password = serializers.CharField(max_length=128)

    def validate_full_name(self, value):
        return ' '.join(value.split())

    def validate_email(self, value):
        value = value.lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError('An account with this email already exists.')
        return value

    def validate_phone(self, value):
        return normalize_phone(value)

    def validate_password(self, value):
        return validate_password_strength(value)

    def create(self, validated_data):
        user, _patient = create_patient_account(validated_data)
        return user


class TokenRefreshSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()


class PasswordResetConfirmSerializer(serializers.Serializer):
    email = serializers.EmailField()
    otp = serializers.CharField(max_length=6)
    new_password = serializers.CharField(max_length=128)

    def validate_new_password(self, value):
        return validate_password_strength(value)


class AppointmentReadSerializer(serializers.ModelSerializer):
    doctor = DoctorSerializer(read_only=True)
    patient = PatientSerializer(read_only=True)

    class Meta:
        model = Appointment
        fields = ['id', 'patient', 'doctor', 'scheduled_at', 'status', 'reason', 'created_at']


class AppointmentCreateSerializer(serializers.Serializer):
    doctor_id = serializers.IntegerField()
    scheduled_at = serializers.DateTimeField()
    reason = serializers.CharField(min_length=8)
    date_of_birth = serializers.DateField()
    gender = serializers.CharField(max_length=10)
    blood_group = serializers.CharField(max_length=5)
    address = serializers.CharField()
    emergency_contact_name = serializers.CharField(max_length=100)
    emergency_contact_phone = serializers.CharField(max_length=20)
    insurance_provider = serializers.CharField(required=False, allow_blank=True, max_length=100)
    insurance_number = serializers.CharField(required=False, allow_blank=True, max_length=50)

    def validate_doctor_id(self, value):
        if not Doctor.objects.filter(id=value, user__is_active=True, is_listed=True).exists():
            raise serializers.ValidationError('Selected doctor was not found.')
        return value

    def validate_emergency_contact_phone(self, value):
        return normalize_phone(value, 'Emergency contact number')

    def validate_date_of_birth(self, value):
        if value >= timezone.localdate():
            raise serializers.ValidationError('Date of birth must be in the past.')
        return value


    def create(self, validated_data):
        request = self.context['request']
        patient_profile = Patient.objects.select_related('user').filter(user_id=request.user.id).first()
        if patient_profile is None:
            raise serializers.ValidationError({'detail': 'Patient profile was not found for this account.'})
        doctor = Doctor.objects.filter(id=validated_data['doctor_id'], user__is_active=True, is_listed=True).first()
        if doctor is None:
            raise serializers.ValidationError({'doctor_id': ['Selected doctor is no longer available.']})
        try:
            appointment = book_patient_appointment(
                patient_profile=patient_profile,
                doctor=doctor,
                scheduled_at=validated_data['scheduled_at'],
                reason=validated_data['reason'],
            )
        except AppointmentServiceError as exc:
            raise serializers.ValidationError({'scheduled_at': [str(exc)]}) from exc
        update_patient_intake(patient_profile, validated_data)
        return appointment


class AppointmentTransitionSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=['confirmed', 'completed', 'cancelled'])


class RecordAttachmentSerializer(serializers.ModelSerializer):
    url = serializers.CharField(source='public_url', read_only=True)

    class Meta:
        model = RecordAttachment
        fields = ['id', 'file_name', 'url', 'uploaded_at']


class MedicalRecordReadSerializer(serializers.ModelSerializer):
    patient = PatientSerializer(read_only=True)
    doctor = DoctorSerializer(read_only=True)
    attachments = serializers.SerializerMethodField()

    class Meta:
        model = MedicalRecord
        fields = ['id', 'patient', 'doctor', 'appointment_id', 'diagnosis', 'symptoms', 'notes', 'created_at', 'attachments']

    def get_attachments(self, obj):
        attachments = getattr(obj, 'uploaded_files', None)
        if attachments is None:
            attachments = RecordAttachment.objects.filter(record=obj).order_by('-uploaded_at')
        return RecordAttachmentSerializer(attachments, many=True).data


class MedicalRecordCreateSerializer(serializers.Serializer):
    patient_id = serializers.IntegerField()
    appointment_id = serializers.IntegerField(required=False, allow_null=True)
    diagnosis = serializers.CharField(max_length=200)
    symptoms = serializers.CharField(required=False, allow_blank=True)
    notes = serializers.CharField(required=False, allow_blank=True)
    report_file = serializers.FileField(required=False, allow_null=True)


class PrescriptionItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = PrescriptionItem
        fields = ['id', 'medicine_name', 'dosage', 'frequency', 'duration_days', 'instructions']


class PrescriptionReadSerializer(serializers.ModelSerializer):
    patient = PatientSerializer(read_only=True)
    doctor = DoctorSerializer(read_only=True)
    items = serializers.SerializerMethodField()

    class Meta:
        model = Prescription
        fields = ['id', 'patient', 'doctor', 'record_id', 'issued_date', 'notes', 'items']

    def get_items(self, obj):
        items = getattr(obj, 'medication_items', None)
        if items is None:
            items = PrescriptionItem.objects.filter(prescription=obj).order_by('id')
        return PrescriptionItemSerializer(items, many=True).data


class PrescriptionCreateSerializer(serializers.Serializer):
    record_id = serializers.IntegerField()
    issued_date = serializers.DateField(required=False)
    notes = serializers.CharField(required=False, allow_blank=True)
    medicine_name = serializers.CharField(max_length=100)
    dosage = serializers.CharField(max_length=50)
    frequency = serializers.CharField(max_length=50)
    duration_days = serializers.IntegerField(min_value=1)
    instructions = serializers.CharField(required=False, allow_blank=True)


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = ['id', 'amount', 'method', 'paid_at', 'reference_no']


class InvoiceSerializer(serializers.ModelSerializer):
    patient = PatientSerializer(read_only=True)
    appointment = AppointmentReadSerializer(read_only=True)
    payments = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = ['id', 'patient', 'appointment', 'total_amount', 'status', 'created_at', 'payments']

    def get_payments(self, obj):
        payments = getattr(obj, 'payment_rows', None)
        if payments is None:
            payments = Payment.objects.filter(invoice=obj).order_by('-paid_at')
        return PaymentSerializer(payments, many=True).data
