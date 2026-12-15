from django.contrib.auth.hashers import make_password
from django.db.models import Q
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.billing.models import Invoice, Payment
from apps.departments.models import Department
from apps.doctors.models import Doctor
from apps.facilities.models import Room
from apps.patients.models import Patient
from apps.prescriptions.models import Prescription, PrescriptionItem
from apps.records.models import MedicalRecord, RecordAttachment
from clinicon_caresync.api_permissions import IsAuthenticatedApiUser
from clinicon_caresync.auth_utils import login_session_user, logout_session_user
from clinicon_caresync.services.account_service import update_patient_intake
from clinicon_caresync.services.appointment_service import AppointmentServiceError, transition_appointment_status
from clinicon_caresync.services.auth_service import AuthServiceError, authenticate_user, issue_auth_tokens, refresh_auth_tokens, serialize_user_payload
from clinicon_caresync.views import (
    build_doctor_slot_calendar,
    build_hospital_profile,
    issue_password_reset_otp,
    record_user_event,
    save_record_attachment,
    send_appointment_created_email,
    send_appointment_status_email,
    send_password_reset_success_email,
    send_prescription_email,
    send_record_email,
    send_registration_email,
    verify_password_reset_otp,
)

from .serializers import (
    AppointmentCreateSerializer,
    AppointmentReadSerializer,
    AppointmentTransitionSerializer,
    DepartmentSerializer,
    DoctorSerializer,
    InvoiceSerializer,
    LoginSerializer,
    MedicalRecordCreateSerializer,
    MedicalRecordReadSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    PatientProfileUpdateSerializer,
    PatientSerializer,
    PrescriptionCreateSerializer,
    PrescriptionReadSerializer,
    RegisterSerializer,
    TokenRefreshSerializer,
)


class APISchemaAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response(
            {
                'openapi': '3.0.0',
                'info': {
                    'title': 'ClinicOn CareSync API',
                    'version': '1.0.0',
                    'description': 'Core SaaS API for authentication, doctors, patients, appointments, records, prescriptions, and billing.',
                },
                'auth': {
                    'type': 'Bearer JWT',
                    'login_endpoint': '/api/auth/login/',
                    'refresh_endpoint': '/api/auth/refresh/',
                },
                'paths': {
                    '/api/auth/login/': ['POST'],
                    '/api/auth/register/': ['POST'],
                    '/api/auth/refresh/': ['POST'],
                    '/api/auth/me/': ['GET'],
                    '/api/auth/password-reset/request/': ['POST'],
                    '/api/auth/password-reset/confirm/': ['POST'],
                    '/api/doctors/': ['GET'],
                    '/api/doctors/{id}/availability/': ['GET'],
                    '/api/departments/': ['GET'],
                    '/api/rooms/': ['GET'],
                    '/api/patients/': ['GET'],
                    '/api/patients/me/': ['GET', 'PATCH'],
                    '/api/appointments/': ['GET', 'POST'],
                    '/api/appointments/{id}/transition/': ['POST'],
                    '/api/appointments/{id}/cancel/': ['POST'],
                    '/api/records/': ['GET', 'POST'],
                    '/api/prescriptions/': ['GET', 'POST'],
                    '/api/billing/invoices/': ['GET'],
                },
            }
        )


class AuthLoginAPIView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate_user(serializer.validated_data['identifier'], serializer.validated_data['password'])
        if user is None:
            return Response({'detail': 'Invalid email/name or password.'}, status=status.HTTP_400_BAD_REQUEST)
        login_session_user(request, user)
        record_user_event(request, user, 'login')
        return Response(issue_auth_tokens(user))


class AuthRegisterAPIView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        send_registration_email(user)
        login_session_user(request, user)
        record_user_event(request, user, 'login')
        return Response(issue_auth_tokens(user), status=status.HTTP_201_CREATED)


class AuthRefreshAPIView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = TokenRefreshSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            token_bundle = refresh_auth_tokens(serializer.validated_data['refresh'])
        except AuthServiceError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(token_bundle)


class AuthMeAPIView(APIView):
    permission_classes = [IsAuthenticatedApiUser]

    def get(self, request):
        payload = serialize_user_payload(request.user)
        if request.user.role == 'doctor':
            doctor = Doctor.objects.select_related('department').filter(user_id=request.user.id).first()
            payload['profile'] = DoctorSerializer(doctor).data if doctor else None
        elif request.user.role == 'patient':
            patient = Patient.objects.filter(user_id=request.user.id).first()
            payload['profile'] = PatientSerializer(patient).data if patient else None
        return Response(payload)


class PasswordResetRequestAPIView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = User.objects.filter(email__iexact=serializer.validated_data['email'], is_active=True).first()
        if user is not None:
            ok, message = issue_password_reset_otp(user)
            if not ok:
                return Response({'detail': message}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'detail': 'If an account exists for this email, an OTP has been sent.'})


class PasswordResetConfirmAPIView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = User.objects.filter(email__iexact=serializer.validated_data['email'], is_active=True).first()
        if user is None:
            return Response({'detail': 'Unable to reset the password. Please request a new OTP.'}, status=status.HTTP_400_BAD_REQUEST)
        valid, message = verify_password_reset_otp(user, serializer.validated_data['otp'])
        if not valid:
            return Response({'detail': message}, status=status.HTTP_400_BAD_REQUEST)
        user.password_hash = make_password(serializer.validated_data['new_password'])
        user.save(update_fields=['password_hash'])
        logout_session_user(request)
        send_password_reset_success_email(user)
        return Response({'detail': 'Password updated successfully.'})


class DoctorViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = DoctorSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        queryset = Doctor.objects.filter(user__is_active=True, is_listed=True).select_related('user', 'department')
        query = self.request.query_params.get('q', '').strip()
        department = self.request.query_params.get('department', '').strip()
        sort = self.request.query_params.get('sort', 'name').strip()
        if query:
            queryset = queryset.filter(
                Q(user__username__icontains=query)
                | Q(specialization__icontains=query)
                | Q(department__name__icontains=query)
                | Q(bio__icontains=query)
            )
        if department.isdigit():
            queryset = queryset.filter(department_id=int(department))
        sort_map = {
            'name': ('user__username',),
            'experience': ('-years_experience', 'user__username'),
            'fee_low': ('consultation_fee', 'user__username'),
            'fee_high': ('-consultation_fee', 'user__username'),
        }
        return queryset.order_by(*sort_map.get(sort, sort_map['name']))

    @action(detail=True, methods=['get'], permission_classes=[AllowAny])
    def availability(self, request, pk=None):
        doctor = self.get_object()
        requested_days = request.query_params.get('days', '10').strip()
        try:
            day_count = max(1, min(int(requested_days), 21))
        except ValueError:
            day_count = 10
        return Response(
            {
                'doctor_id': doctor.id,
                'doctor_name': doctor.user.username,
                'availability_text': doctor.availability,
                'slot_minutes': build_hospital_profile()['appointment_slot_minutes'],
                'calendar': build_doctor_slot_calendar(doctor, build_hospital_profile(), day_count=day_count),
            }
        )


class DepartmentViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = DepartmentSerializer
    permission_classes = [AllowAny]
    queryset = Department.objects.order_by('name')


class RoomViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    permission_classes = [AllowAny]

    def list(self, request, *args, **kwargs):
        rooms = Room.with_occupancy().order_by('room_number')
        data = [
            {
                'id': room.id,
                'room_number': room.room_number,
                'room_type': room.room_type,
                'status': room.operational_status,
                'daily_rate': room.daily_rate,
            }
            for room in rooms
        ]
        return Response(data)


class PatientViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    serializer_class = PatientSerializer
    permission_classes = [IsAuthenticatedApiUser]

    def get_queryset(self):
        queryset = Patient.objects.select_related('user')
        user = self.request.user
        if user.role in {'admin', 'staff'}:
            return queryset.order_by('user__username')
        if user.role == 'doctor':
            doctor = Doctor.objects.filter(user_id=user.id).first()
            return queryset.filter(appointment__doctor=doctor).distinct().order_by('user__username')
        return queryset.filter(user_id=user.id).order_by('pk')

    def get_serializer_class(self):
        if self.action in {'partial_update', 'update', 'me'}:
            return PatientProfileUpdateSerializer
        return PatientSerializer

    @action(detail=False, methods=['get', 'patch'], permission_classes=[IsAuthenticatedApiUser])
    def me(self, request):
        patient = Patient.objects.select_related('user').filter(user_id=request.user.id).first()
        if patient is None:
            return Response({'detail': 'Patient profile was not found.'}, status=status.HTTP_404_NOT_FOUND)
        if request.method.lower() == 'get':
            return Response(PatientSerializer(patient).data)
        serializer = PatientProfileUpdateSerializer(patient, data=request.data, partial=True, context={'request': request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(PatientSerializer(patient).data)

    def partial_update(self, request, *args, **kwargs):
        instance = self.get_object()
        if request.user.role not in {'admin', 'staff'} and instance.user_id != request.user.id:
            return Response({'detail': 'You do not have access to this patient profile.'}, status=status.HTTP_403_FORBIDDEN)
        serializer = PatientProfileUpdateSerializer(instance, data=request.data, partial=True, context={'request': request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(PatientSerializer(instance).data)


class AppointmentViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticatedApiUser]

    def get_queryset(self):
        queryset = Appointment.objects.select_related('patient__user', 'doctor__user', 'doctor__department')
        user = self.request.user
        if user.role in {'admin', 'staff'}:
            return queryset.order_by('-scheduled_at')
        if user.role == 'doctor':
            doctor = Doctor.objects.filter(user_id=user.id).first()
            return queryset.filter(doctor=doctor).order_by('-scheduled_at')
        patient = Patient.objects.filter(user_id=user.id).first()
        return queryset.filter(patient=patient).order_by('-scheduled_at')

    def get_serializer_class(self):
        if self.action == 'create':
            return AppointmentCreateSerializer
        if self.action == 'transition':
            return AppointmentTransitionSerializer
        return AppointmentReadSerializer

    def create(self, request, *args, **kwargs):
        if request.user.role != 'patient':
            return Response({'detail': 'Only patient accounts can create appointments through this endpoint.'}, status=status.HTTP_403_FORBIDDEN)
        serializer = self.get_serializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        appointment = serializer.save()
        send_appointment_created_email(appointment)
        return Response(AppointmentReadSerializer(appointment).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def transition(self, request, pk=None):
        appointment = self.get_object()
        if request.user.role == 'doctor':
            doctor = Doctor.objects.filter(user_id=request.user.id).first()
            if doctor is None or appointment.doctor_id != doctor.id:
                return Response({'detail': 'You do not have access to this appointment.'}, status=status.HTTP_403_FORBIDDEN)
        elif request.user.role not in {'admin', 'staff'}:
            return Response({'detail': 'Only doctors or admins can change appointment status.'}, status=status.HTTP_403_FORBIDDEN)
        serializer = AppointmentTransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            appointment, _invoice = transition_appointment_status(
                appointment,
                serializer.validated_data['status'],
                invoice_amount=appointment.doctor.consultation_fee,
            )
        except AppointmentServiceError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        send_appointment_status_email(appointment)
        return Response(AppointmentReadSerializer(appointment).data)

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        appointment = self.get_object()
        if request.user.role == 'patient':
            patient = Patient.objects.filter(user_id=request.user.id).first()
            if patient is None or appointment.patient_id != patient.id:
                return Response({'detail': 'You do not have access to this appointment.'}, status=status.HTTP_403_FORBIDDEN)
        elif request.user.role not in {'admin', 'staff'}:
            return Response({'detail': 'Only patients or admins can cancel appointments here.'}, status=status.HTTP_403_FORBIDDEN)
        try:
            appointment, _invoice = transition_appointment_status(appointment, 'cancelled')
        except AppointmentServiceError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        send_appointment_status_email(appointment)
        return Response(AppointmentReadSerializer(appointment).data)


class MedicalRecordViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticatedApiUser]

    def get_queryset(self):
        queryset = MedicalRecord.objects.select_related('patient__user', 'doctor__user', 'doctor__department').order_by('-created_at')
        user = self.request.user
        if user.role in {'admin', 'staff'}:
            return queryset
        if user.role == 'doctor':
            doctor = Doctor.objects.filter(user_id=user.id).first()
            return queryset.filter(doctor=doctor)
        patient = Patient.objects.filter(user_id=user.id).first()
        return queryset.filter(patient=patient)

    def get_serializer_class(self):
        if self.action == 'create':
            return MedicalRecordCreateSerializer
        return MedicalRecordReadSerializer

    def create(self, request, *args, **kwargs):
        if request.user.role != 'doctor':
            return Response({'detail': 'Only doctors can create medical records through this endpoint.'}, status=status.HTTP_403_FORBIDDEN)
        doctor = Doctor.objects.filter(user_id=request.user.id).first()
        if doctor is None:
            return Response({'detail': 'Doctor profile was not found.'}, status=status.HTTP_404_NOT_FOUND)
        serializer = MedicalRecordCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        patient = Patient.objects.filter(id=serializer.validated_data['patient_id']).first()
        appointment = None
        if serializer.validated_data.get('appointment_id'):
            appointment = Appointment.objects.filter(id=serializer.validated_data['appointment_id'], doctor=doctor).first()
            if appointment is None:
                return Response({'detail': 'Linked appointment was not found for this doctor.'}, status=status.HTTP_400_BAD_REQUEST)
        if patient is None:
            return Response({'detail': 'Patient profile was not found.'}, status=status.HTTP_400_BAD_REQUEST)
        record = MedicalRecord.objects.create(
            patient=patient,
            doctor=doctor,
            appointment=appointment,
            diagnosis=serializer.validated_data['diagnosis'],
            symptoms=serializer.validated_data.get('symptoms', ''),
            notes=serializer.validated_data.get('notes', ''),
            created_at=timezone.now(),
        )
        save_record_attachment(record, serializer.validated_data.get('report_file'))
        send_record_email(record)
        return Response(MedicalRecordReadSerializer(record).data, status=status.HTTP_201_CREATED)


class PrescriptionViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticatedApiUser]

    def get_queryset(self):
        queryset = Prescription.objects.select_related('patient__user', 'doctor__user', 'doctor__department', 'record').order_by('-issued_date', '-id')
        user = self.request.user
        if user.role in {'admin', 'staff'}:
            return queryset
        if user.role == 'doctor':
            doctor = Doctor.objects.filter(user_id=user.id).first()
            return queryset.filter(doctor=doctor)
        patient = Patient.objects.filter(user_id=user.id).first()
        return queryset.filter(patient=patient)

    def get_serializer_class(self):
        if self.action == 'create':
            return PrescriptionCreateSerializer
        return PrescriptionReadSerializer

    def create(self, request, *args, **kwargs):
        if request.user.role != 'doctor':
            return Response({'detail': 'Only doctors can create prescriptions through this endpoint.'}, status=status.HTTP_403_FORBIDDEN)
        doctor = Doctor.objects.filter(user_id=request.user.id).first()
        if doctor is None:
            return Response({'detail': 'Doctor profile was not found.'}, status=status.HTTP_404_NOT_FOUND)
        serializer = PrescriptionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        record = MedicalRecord.objects.filter(id=serializer.validated_data['record_id'], doctor=doctor).first()
        if record is None:
            return Response({'detail': 'Medical record was not found for this doctor.'}, status=status.HTTP_400_BAD_REQUEST)
        prescription = Prescription.objects.create(
            record=record,
            patient=record.patient,
            doctor=doctor,
            issued_date=serializer.validated_data.get('issued_date') or timezone.localdate(),
            notes=serializer.validated_data.get('notes', ''),
        )
        PrescriptionItem.objects.create(
            prescription=prescription,
            medicine_name=serializer.validated_data['medicine_name'],
            dosage=serializer.validated_data['dosage'],
            frequency=serializer.validated_data['frequency'],
            duration_days=serializer.validated_data['duration_days'],
            instructions=serializer.validated_data.get('instructions', ''),
        )
        send_prescription_email(prescription)
        return Response(PrescriptionReadSerializer(prescription).data, status=status.HTTP_201_CREATED)


class InvoiceViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = InvoiceSerializer
    permission_classes = [IsAuthenticatedApiUser]

    def get_queryset(self):
        queryset = Invoice.objects.select_related('patient__user', 'appointment__doctor__user', 'appointment__doctor__department').order_by('-created_at')
        user = self.request.user
        if user.role in {'admin', 'staff'}:
            return queryset
        if user.role == 'doctor':
            doctor = Doctor.objects.filter(user_id=user.id).first()
            return queryset.filter(appointment__doctor=doctor)
        patient = Patient.objects.filter(user_id=user.id).first()
        return queryset.filter(patient=patient)
