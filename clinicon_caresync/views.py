from collections import defaultdict
import secrets
from pathlib import Path
from datetime import datetime, timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.cache import cache
from django.core.files.storage import FileSystemStorage
from django.core.paginator import Paginator
from django.http import FileResponse, Http404, HttpResponse
from django.db import transaction
from django.db.models import Case, DateTimeField, F, Q, Sum, When
from django.db.models.functions import Greatest
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from apps.accounts.models import DoctorRegistrationRequest, LoginEvent, PasswordResetOTP, SystemSetting, User
from apps.appointments.models import Appointment
from apps.billing.models import Invoice, Payment
from apps.departments.models import Department
from apps.doctors.models import Doctor
from apps.facilities.models import Admission, Room
from apps.patients.models import Patient
from apps.prescriptions.models import Prescription, PrescriptionItem
from apps.records.models import MedicalRecord, RecordAttachment

from django.core.exceptions import ValidationError
from .schedule import daily_slots, parse_doctor_availability
from .mailer import send_platform_email
from .pdf_service import build_invoice_pdf, build_prescription_pdf
from .services import appointment_service
from .services.account_service import (
    build_unique_username as service_build_unique_username,
    create_doctor_account as service_create_doctor_account,
    create_patient_account as service_create_patient_account,
    update_patient_intake as service_update_patient_intake,
)

from .auth_utils import (
    get_role_dashboard_url,
    get_session_user,
    login_required,
    login_session_user,
    logout_session_user,
    portal_login_url, LOGIN_PATHS,
    role_required,
    verify_password,
)
from .forms import (
    SYSTEM_SETTINGS_CACHE_KEY,
    ACTIVE_BOOKING_STATUSES,
    PROFILE_PLACEHOLDER_BLOOD,
    PROFILE_PLACEHOLDER_DOB,
    PROFILE_PLACEHOLDER_GENDER,
    AdminDepartmentForm,
    AdminDoctorAccountForm,
    AdminDoctorProfileForm,
    AdminPatientProfileForm,
    AdminRoomForm,
    AppointmentBookingForm,
    DoctorPrescriptionForm,
    DoctorRecordForm,
    DoctorRegistrationRequestForm,
    DoctorSelfProfileForm,
    ForgotPasswordRequestForm,
    PasswordResetOTPForm,
    PatientRegistrationForm,
    PatientSelfProfileForm,
    PortalLoginForm,
    SystemSettingsForm,
    SYSTEM_SETTING_DEFAULTS,
)

FLASH_KEY = 'app_flash'
LOGIN_FAILURES_KEY = 'login_failures'
LOGIN_LOCKED_UNTIL_KEY = 'login_locked_until'
LOGIN_MAX_ATTEMPTS = 5
LOGIN_LOCK_MINUTES = 5
PROFILE_PLACEHOLDER_GENDER = 'Other'
PROFILE_PLACEHOLDER_BLOOD = 'N/A'

HOSPITAL_PROFILE_CACHE_KEY = 'clinicon:hospital-profile:v1'


def clear_runtime_caches():
    cache.delete_many([SYSTEM_SETTINGS_CACHE_KEY, HOSPITAL_PROFILE_CACHE_KEY])


def set_flash(request, kind, text):
    request.session[FLASH_KEY] = {'kind': kind, 'text': text}
    request.session.modified = True


def pop_flash(request):
    flash = request.session.pop(FLASH_KEY, None)
    request.session.modified = True
    return flash


def safe_next_url(request, value, default='/appointments/'):
    if value and url_has_allowed_host_and_scheme(value, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return value
    return default


def clear_login_guard(request):
    request.session.pop(LOGIN_FAILURES_KEY, None)
    request.session.pop(LOGIN_LOCKED_UNTIL_KEY, None)
    request.session.modified = True


def get_login_lock_minutes(request):
    locked_until_value = request.session.get(LOGIN_LOCKED_UNTIL_KEY)
    if not locked_until_value:
        return 0

    try:
        locked_until = datetime.fromisoformat(locked_until_value)
    except ValueError:
        clear_login_guard(request)
        return 0

    if timezone.is_naive(locked_until):
        locked_until = timezone.make_aware(locked_until, timezone.get_current_timezone())

    remaining_seconds = int((locked_until - timezone.now()).total_seconds())
    if remaining_seconds <= 0:
        clear_login_guard(request)
        return 0
    return max(1, (remaining_seconds + 59) // 60)


def record_login_failure(request):
    failures = int(request.session.get(LOGIN_FAILURES_KEY, 0)) + 1
    if failures >= LOGIN_MAX_ATTEMPTS:
        request.session[LOGIN_FAILURES_KEY] = 0
        request.session[LOGIN_LOCKED_UNTIL_KEY] = (timezone.now() + timedelta(minutes=LOGIN_LOCK_MINUTES)).isoformat()
    else:
        request.session[LOGIN_FAILURES_KEY] = failures
    request.session.modified = True


def default_post_login_path(user, requested_path):
    if requested_path == '/dashboard/':
        return get_role_dashboard_url(user)
    if requested_path and requested_path != '/appointments/':
        return requested_path
    if user.role == 'patient':
        return '/appointments/'
    return get_role_dashboard_url(user)


def build_unique_username(base_name):
    return service_build_unique_username(base_name)


def patient_profile_is_complete(patient_profile):
    if patient_profile is None:
        return False
    return (
        patient_profile.date_of_birth
        and patient_profile.date_of_birth != PROFILE_PLACEHOLDER_DOB
        and patient_profile.blood_group
        and patient_profile.blood_group != PROFILE_PLACEHOLDER_BLOOD
        and bool((patient_profile.address or '').strip())
        and bool((patient_profile.emergency_contact_name or '').strip())
        and bool((patient_profile.emergency_contact_phone or '').strip())
    )


@transaction.atomic
def create_patient_account(cleaned_data):
    return service_create_patient_account(cleaned_data)


@transaction.atomic
def create_doctor_account(cleaned_data):
    return service_create_doctor_account(cleaned_data)


def update_patient_intake(patient_profile, cleaned_data):
    return service_update_patient_intake(patient_profile, cleaned_data)


def fetch_patient_profile(app_user):
    if app_user is None:
        return None
    return Patient.objects.select_related('user').filter(user_id=app_user.id).first()


def fetch_doctor_profile(app_user):
    if app_user is None:
        return None
    return Doctor.objects.select_related('user', 'department').filter(user_id=app_user.id).first()


def get_client_ip(request):
    forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded_for:
        return forwarded_for.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '')


def record_user_event(request, user, event_type):
    try:
        LoginEvent.objects.create(
            user=user,
            event_type=event_type,
            ip_address=get_client_ip(request),
            created_at=timezone.now(),
        )
    except Exception:
        return None
    return True


def get_system_settings_map():
    cached = cache.get(SYSTEM_SETTINGS_CACHE_KEY)
    if cached is not None:
        return cached
    try:
        settings_map = {item.setting_key: item.setting_value for item in SystemSetting.objects.all()}
    except Exception:
        settings_map = {}
    cache.set(SYSTEM_SETTINGS_CACHE_KEY, settings_map, 300)
    return settings_map


def build_hospital_profile():
    cached = cache.get(HOSPITAL_PROFILE_CACHE_KEY)
    if cached is not None:
        return cached
    settings_map = dict(SYSTEM_SETTING_DEFAULTS)
    settings_map.update(get_system_settings_map())
    profile = {
        'name': settings_map['hospital_name'],
        'tagline': settings_map['hospital_tagline'],
        'address': settings_map['hospital_address'],
        'support_email': settings_map['support_email'],
        'support_phone': settings_map['support_phone'],
        'emergency_phone': settings_map['emergency_phone'],
        'appointment_slot_minutes': int(settings_map['appointment_slot_minutes']),
        'booking_lead_minutes': int(settings_map['booking_lead_minutes']),
    }
    cache.set(HOSPITAL_PROFILE_CACHE_KEY, profile, 300)
    return profile


def internal_notification_emails(*skip_emails):
    support_email = (build_hospital_profile().get('support_email') or '').strip().lower()
    blocked = {(email or '').strip().lower() for email in skip_emails if email}
    if support_email and support_email not in blocked:
        return [support_email]
    return []


def create_doctor_account_from_request(join_request):
    created_at = timezone.now()
    user = User.objects.create(
        username=build_unique_username(join_request.full_name),
        email=join_request.email,
        phone=join_request.phone,
        role='doctor',
        password_hash=join_request.password_hash,
        is_active=True,
        created_at=created_at,
    )
    doctor = Doctor.objects.create(
        user=user,
        department_id=join_request.department_id,
        license_no=join_request.license_no,
        specialization=join_request.specialization,
        years_experience=join_request.years_experience,
        bio=join_request.bio,
        consultation_fee=join_request.consultation_fee,
        availability=join_request.availability,
    )
    return user, doctor


def attach_record_files(records):
    records = list(records)
    if not records:
        return records

    file_map = defaultdict(list)
    for attachment in RecordAttachment.objects.filter(record_id__in=[record.id for record in records]).order_by('record_id', 'id'):
        file_map[attachment.record_id].append(attachment)

    for record in records:
        record.uploaded_files = file_map.get(record.id, [])
    return records


def save_record_attachment(record, uploaded_file):
    if not uploaded_file:
        return None

    upload_root = settings.MEDIA_ROOT / 'record_uploads'
    storage = FileSystemStorage(location=upload_root)
    extension = ''.join(Path(uploaded_file.name).suffixes).lower() or '.bin'
    stored_name = storage.save(f"{timezone.now().strftime('%Y%m%d%H%M%S')}_{secrets.token_hex(8)}{extension}", uploaded_file)
    return RecordAttachment.objects.create(
        record=record,
        file_name=uploaded_file.name,
        file_path=f"record_uploads/{stored_name}",
        uploaded_at=timezone.now(),
    )


def send_registration_email(user):
    hospital_profile = build_hospital_profile()
    send_platform_email(
        'Welcome to ClinicOn CareSync',
        [user.email],
        f'Hello {user.username},',
        [
            'You can now request appointments and review treatment updates online.',
            'Use your registered email and password whenever you need to sign in.',
        ],
        summary='Your patient account is ready.',
        facts=[
            ('Registered email', user.email),
            ('Support', hospital_profile['support_phone']),
        ],
        cta_label='Open Appointment Desk',
        cta_url='/login',
    )


def send_doctor_request_email(join_request):
    department_name = Department.objects.filter(id=join_request.department_id).values_list('name', flat=True).first() or 'Hospital Department'
    send_platform_email(
        'Doctor registration request received',
        [join_request.email],
        f'Hello {join_request.full_name},',
        [
            'Your request is now with the hospital admin team.',
            'You will receive another email after review.',
        ],
        summary='Your doctor access request has been submitted.',
        facts=[
            ('Department', department_name),
            ('Requested email', join_request.email),
        ],
        bcc=internal_notification_emails(join_request.email),
    )


def send_doctor_account_email(email, full_name, raw_password):
    send_platform_email(
        'Your doctor account is ready',
        [email],
        f'Hello {full_name},',
        [
            'Your doctor account has been created by the admin team.',
            'Please sign in and review your profile and availability.',
        ],
        summary='You can now access the doctor workspace.',
        facts=[
            ('Login email', email),
            ('Temporary password', raw_password),
        ],
        cta_label='Open Login',
        cta_url='/doctor/login',
    )


def send_doctor_request_approved_email(user):
    send_platform_email(
        'Doctor registration approved',
        [user.email],
        f'Hello {user.username},',
        [
            'Your registration request has been approved.',
            'Please sign in and update your profile details if needed.',
        ],
        summary='You can now access the doctor workspace.',
        facts=[('Login email', user.email)],
        cta_label='Open Login',
        cta_url='/doctor/login',
    )


def send_appointment_created_email(appointment):
    scheduled_text = timezone.localtime(appointment.scheduled_at).strftime('%d %b %Y, %I:%M %p')
    shared_facts = [
        ('Doctor', appointment.doctor.user.username),
        ('Department', appointment.doctor.department.name),
        ('Scheduled time', scheduled_text),
        ('Status', 'Pending'),
    ]
    send_platform_email(
        'Appointment request received',
        [appointment.patient.user.email],
        f'Hello {appointment.patient.user.username},',
        [
            'Your appointment request has been recorded successfully.',
            'You will receive another update when the request is confirmed or changed.',
        ],
        summary='Your visit request is now under review.',
        facts=shared_facts,
        cta_label='Open Patient Dashboard',
        cta_url='/dashboard/patient/',
        bcc=internal_notification_emails(appointment.patient.user.email),
    )
    if appointment.doctor.user.email:
        send_platform_email(
            'New appointment request assigned',
            [appointment.doctor.user.email],
            f'Hello {appointment.doctor.user.username},',
            [
                'A new appointment request has been added to your queue.',
                f'Reason: {appointment.reason}',
            ],
            summary='A patient has requested a visit.',
            facts=[
                ('Patient', appointment.patient.user.username),
                ('Scheduled time', scheduled_text),
                ('Status', 'Pending'),
            ],
            cta_label='Open Doctor Dashboard',
            cta_url='/dashboard/doctor/',
        )


def send_appointment_status_email(appointment):
    scheduled_text = timezone.localtime(appointment.scheduled_at).strftime('%d %b %Y, %I:%M %p')
    status_label = appointment.status.title()
    send_platform_email(
        f'Appointment {status_label}',
        [appointment.patient.user.email],
        f'Hello {appointment.patient.user.username},',
        [
            f'Your appointment with {appointment.doctor.user.username} is now {appointment.status}.',
            'Check your dashboard for the latest visit details.',
        ],
        summary=f'Your appointment status has changed to {status_label}.',
        facts=[
            ('Doctor', appointment.doctor.user.username),
            ('Department', appointment.doctor.department.name),
            ('Scheduled time', scheduled_text),
            ('Status', status_label),
        ],
        cta_label='Open Patient Dashboard',
        cta_url='/dashboard/patient/',
        bcc=internal_notification_emails(appointment.patient.user.email),
    )
    if appointment.doctor.user.email:
        send_platform_email(
            f'Appointment {status_label}',
            [appointment.doctor.user.email],
            f'Hello {appointment.doctor.user.username},',
            [
                f'The appointment linked to {appointment.patient.user.username} is now {appointment.status}.',
            ],
            summary='Appointment status updated.',
            facts=[
                ('Patient', appointment.patient.user.username),
                ('Scheduled time', scheduled_text),
                ('Status', status_label),
            ],
            cta_label='Open Doctor Dashboard',
            cta_url='/dashboard/doctor/',
        )


def send_record_email(record):
    send_platform_email(
        'New medical record added',
        [record.patient.user.email],
        f'Hello {record.patient.user.username},',
        [
            'A doctor has updated your medical record.',
            'You can review the latest notes and uploaded reports from your dashboard.',
        ],
        summary='Your medical record has been updated.',
        facts=[
            ('Doctor', record.doctor.user.username),
            ('Diagnosis', record.diagnosis),
        ],
        cta_label='Open Patient Dashboard',
        cta_url='/dashboard/patient/#patient-records',
    )


def send_prescription_email(prescription):
    send_platform_email(
        'New prescription added',
        [prescription.patient.user.email],
        f'Hello {prescription.patient.user.username},',
        [
            'A new prescription has been added to your care record.',
            'Please review the medicines and instructions before your next dose.',
        ],
        summary='Your prescription is ready to review.',
        facts=[
            ('Doctor', prescription.doctor.user.username),
            ('Issued date', prescription.issued_date.strftime('%d %b %Y')),
        ],
        cta_label='Open Patient Dashboard',
        cta_url='/dashboard/patient/#patient-prescriptions',
    )


def send_password_reset_success_email(user):
    send_platform_email(
        'Your password has been changed',
        [user.email],
        f'Hello {user.username},',
        [
            'Your password was updated successfully.',
            'If you did not perform this action, contact the hospital support team immediately.',
        ],
        summary='Your account password has been updated.',
        cta_label='Open Login',
        cta_url=LOGIN_PATHS[user.role],
    )


def issue_password_reset_otp(user):
    recent_token = PasswordResetOTP.objects.filter(
        user=user,
        used_at__isnull=True,
        created_at__gte=timezone.now() - timedelta(seconds=60),
    ).order_by('-created_at').first()
    if recent_token is not None:
        return False, 'Please wait one minute before requesting another OTP.'

    PasswordResetOTP.objects.filter(user=user, used_at__isnull=True).update(used_at=timezone.now())
    otp = f'{secrets.randbelow(1000000):06d}'
    expires_at = timezone.now() + timedelta(minutes=settings.PASSWORD_RESET_OTP_MINUTES)
    token = PasswordResetOTP.objects.create(
        user=user,
        code_hash=make_password(otp),
        attempts=0,
        expires_at=expires_at,
        used_at=None,
        created_at=timezone.now(),
    )
    delivered = send_platform_email(
        'Password reset OTP',
        [user.email],
        f'Hello {user.username},',
        [
            f'This OTP expires in {settings.PASSWORD_RESET_OTP_MINUTES} minutes.',
            'Do not share this code with anyone.',
        ],
        summary='Use the secure code below to reset your password.',
        highlight=otp,
        facts=[('Expiry', f'{settings.PASSWORD_RESET_OTP_MINUTES} minutes')],
    )
    if not delivered:
        token.used_at = timezone.now()
        token.save(update_fields=['used_at'])
        return False, 'We could not send the code. Please try again or contact the hospital.'
    return True, None


def verify_password_reset_otp(user, otp):
    token = PasswordResetOTP.objects.filter(user=user, used_at__isnull=True).order_by('-created_at').first()
    if token is None:
        return False, 'Request a new OTP to continue.'
    if token.expires_at <= timezone.now():
        token.used_at = timezone.now()
        token.save(update_fields=['used_at'])
        return False, 'This OTP has expired. Please request a new one.'
    if token.attempts >= settings.PASSWORD_RESET_OTP_MAX_ATTEMPTS:
        return False, 'Too many invalid attempts. Please request a new OTP.'
    if not check_password(otp, token.code_hash):
        token.attempts += 1
        token.save(update_fields=['attempts'])
        return False, 'Invalid OTP. Please try again.'

    token.used_at = timezone.now()
    token.save(update_fields=['used_at'])
    return True, None


def build_department_cards(limit=None):
    departments = list(Department.objects.order_by('name'))
    if limit is not None:
        departments = departments[:limit]
    return [
        {
            'department': department,
            'doctor_total': Doctor.objects.filter(department=department, user__is_active=True, is_listed=True).count(),
        }
        for department in departments
    ]


def build_room_type_snapshot(limit=None):
    rooms = list(Room.with_occupancy().order_by('room_number'))
    room_types = []
    for room_type in sorted({room.room_type for room in rooms}):
        matching_rooms = [room for room in rooms if room.room_type == room_type]
        room_types.append(
            {
                'name': room_type,
                'total': len(matching_rooms),
                'available': len([room for room in matching_rooms if room.operational_status == 'available']),
            }
        )
    if limit is not None:
        return room_types[:limit]
    return room_types


def attach_prescription_items(prescriptions):
    prescriptions = list(prescriptions)
    if not prescriptions:
        return prescriptions

    item_map = defaultdict(list)
    for item in PrescriptionItem.objects.filter(prescription_id__in=[prescription.id for prescription in prescriptions]).order_by('prescription_id', 'id'):
        item_map[item.prescription_id].append(item)

    for prescription in prescriptions:
        prescription.medication_items = item_map.get(prescription.id, [])
    return prescriptions


def build_status_bands(total_items, grouped_counts, labels):
    bands = []
    for key, label in labels:
        count = grouped_counts.get(key, 0)
        share = round((count / total_items) * 100) if total_items else 0
        bands.append({'key': key, 'label': label, 'count': count, 'share': share})
    return bands





def build_page_link(base_params, page_param, page_number, anchor=''):
    params = dict(base_params)
    if page_number and int(page_number) > 1:
        params[page_param] = str(page_number)
    else:
        params.pop(page_param, None)
    query = urlencode(params)
    suffix = f'#{anchor}' if anchor else ''
    return f'?{query}{suffix}' if query else f'?{page_param}=1{suffix}'



def paginate_for_template(items, request, page_param, per_page=8, anchor=''):
    params = {key: value for key, value in request.GET.items() if value and key != page_param}
    paginator = Paginator(items, per_page)
    page_obj = paginator.get_page(request.GET.get(page_param) or 1)
    links = []
    start_page = max(1, page_obj.number - 2)
    end_page = min(paginator.num_pages, page_obj.number + 2)
    for page_number in range(start_page, end_page + 1):
        links.append(
            {
                'number': page_number,
                'url': build_page_link(params, page_param, page_number, anchor=anchor),
                'is_current': page_number == page_obj.number,
            }
        )
    return page_obj, {
        'has_multiple': paginator.num_pages > 1,
        'current': page_obj.number,
        'total_pages': paginator.num_pages,
        'links': links,
        'prev_url': build_page_link(params, page_param, page_obj.previous_page_number(), anchor=anchor) if page_obj.has_previous() else '',
        'next_url': build_page_link(params, page_param, page_obj.next_page_number(), anchor=anchor) if page_obj.has_next() else '',
    }



def build_doctor_slot_calendar(doctor_profile, hospital_profile, day_count=10):
    if doctor_profile is None or not doctor_profile.user.is_active:
        return []
    try:
        schedule = parse_doctor_availability(doctor_profile.availability)
    except ValidationError:
        return []
    slot_minutes = max(5, hospital_profile['appointment_slot_minutes'])
    interval = timedelta(minutes=slot_minutes)
    now = timezone.localtime()
    earliest = now + timedelta(minutes=hospital_profile['booking_lead_minutes'])
    booked_slots = list(Appointment.objects.filter(
        doctor=doctor_profile, status__in=ACTIVE_BOOKING_STATUSES,
        scheduled_at__gt=now - interval, scheduled_at__lt=now + timedelta(days=day_count),
    ).values_list('scheduled_at', flat=True))

    calendar_days = []
    for offset in range(day_count):
        slot_date = now.date() + timedelta(days=offset)
        if slot_date.weekday() not in schedule[0]:
            continue
        slots = []
        for current_slot in daily_slots(schedule, slot_date, slot_minutes):
            slot_value = current_slot.strftime('%Y-%m-%dT%H:%M')
            is_open = current_slot > earliest and all(abs(current_slot - old) >= interval for old in booked_slots)
            slots.append(
                {
                    'label': timezone.localtime(current_slot).strftime('%I:%M %p'),
                    'value': slot_value,
                    'is_available': is_open,
                }
            )

        calendar_days.append(
            {
                'label': slot_date.strftime('%a'),
                'date': slot_date.strftime('%d %b'),
                'iso_date': slot_date.isoformat(),
                'slots': slots,
                'open_count': len([slot for slot in slots if slot['is_available']]),
            }
        )
    return calendar_days



def user_can_view_record(user, record):
    if user.role in {'admin', 'staff'}:
        return True
    if user.role == 'doctor':
        return record.doctor.user_id == user.id
    return record.patient.user_id == user.id


def user_can_view_prescription(user, prescription):
    if user.role in {'admin', 'staff'}:
        return True
    if user.role == 'doctor':
        return prescription.doctor.user_id == user.id
    return prescription.patient.user_id == user.id



def user_can_view_invoice(user, invoice):
    if user.role in {'admin', 'staff'}:
        return True
    if user.role == 'patient':
        return invoice.patient.user_id == user.id
    return bool(invoice.appointment_id and invoice.appointment.doctor.user_id == user.id)


def apply_doctor_filters(queryset, search_term='', department_id='', sort_key='name'):
    if search_term:
        queryset = queryset.filter(
            Q(user__username__icontains=search_term)
            | Q(specialization__icontains=search_term)
            | Q(department__name__icontains=search_term)
            | Q(bio__icontains=search_term)
        )

    if department_id.isascii() and department_id.isdecimal() and len(department_id) <= 10:
        queryset = queryset.filter(department_id=int(department_id))

    sort_map = {
        'name': ('user__username',),
        'fee_low': ('consultation_fee', 'user__username'),
        'fee_high': ('-consultation_fee', 'user__username'),
        'experience': ('-years_experience', 'user__username'),
    }
    return queryset.order_by(*sort_map.get(sort_key, sort_map['name']))


def visitor_contacts():
    # Do not publish the placeholder phone numbers, address or email on a new installation.
    saved = get_system_settings_map()
    return {
        name: saved[key] for name, key in (
            ('phone', 'support_phone'), ('email', 'support_email'), ('address', 'hospital_address')
        ) if saved.get(key) and saved[key] != SYSTEM_SETTING_DEFAULTS.get(key)
    }


def build_context(request, **extra):
    unread = 0
    viewer = get_session_user(request)
    if viewer and request.path.startswith('/dashboard/'):
        from apps.operations.models import Notice
        unread = Notice.objects.filter(recipient=viewer, due__lte=timezone.now(), read_at=None).count()
    context = {
        'unread_notices': unread,
        'visitor': visitor_contacts(),
        'app_user': get_session_user(request),
        'flash': pop_flash(request),
        'current_year': timezone.localdate().year,
        'hospital_profile': build_hospital_profile(),
    }
    context.update(extra)
    return context


def render_page(request, template_name, context):
    response = render(request, template_name, context)
    response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response['Pragma'] = 'no-cache'
    response['Expires'] = '0'
    return response


def home(request):
    specialties = Department.objects.filter(doctor__user__is_active=True, doctor__is_listed=True).distinct().order_by('name')[:6]
    return render_page(request, 'public/index.html', build_context(request, specialties=specialties))


def sign_in(request, form, role):
    if not form.is_valid():
        return None
    lock_minutes = get_login_lock_minutes(request)
    if lock_minutes:
        form.add_error(None, f'Too many login attempts. Please wait {lock_minutes} minute(s) and try again.')
        return None
    identifier = form.cleaned_data['identifier'].strip()
    user = User.objects.filter(email__iexact=identifier).first() or User.objects.filter(username__iexact=identifier).first()
    if not user or not user.is_active or not verify_password(form.cleaned_data['password'], user.password_hash) or user.role != role:
        record_login_failure(request)
        form.add_error(None, f'Unable to sign in. Check your details and use the {role} portal for a {role} account.')
        return None
    clear_login_guard(request)
    login_session_user(request, user)
    record_user_event(request, user, 'login')
    set_flash(request, 'success', f'Welcome back, {user.username}.')
    return user


def portal_destination(request, role):
    target = safe_next_url(request, request.POST.get('next') or request.GET.get('next'), '')
    allowed = [f'/dashboard/{role}/', '/dashboard/operations/', '/records/attachments/', '/prescriptions/', '/billing/']
    if role == 'patient':
        allowed.append('/appointments/')
    if role == 'staff':
        allowed.append('/dashboard/admin/')
    return target if target.startswith(tuple(allowed)) else '/dashboard/'


@require_http_methods(['GET', 'POST'])
def login_view(request, role):
    user = get_session_user(request)
    target = portal_destination(request, role)
    if user and user.role == role:
        return redirect(default_post_login_path(user, target))
    form = PortalLoginForm(request.POST if request.method == 'POST' and not user else None, prefix='login')
    if form.is_bound:
        signed_in = sign_in(request, form, role)
        if signed_in:
            return redirect(default_post_login_path(signed_in, target))
    return render_page(request, 'accounts/portal_login.html', build_context(
        request, role=role, login_form=form, next_url=target,
    ))


def logout_view(request):
    app_user = get_session_user(request)
    if app_user is not None:
        record_user_event(request, app_user, 'logout')
    logout_session_user(request)
    set_flash(request, 'success', 'You have been signed out of ClinicOn CareSync.')
    return redirect(LOGIN_PATHS.get(request.GET.get('portal'), '/'))


def password_reset_view(request):
    request_form = ForgotPasswordRequestForm(prefix='request')
    otp_form = PasswordResetOTPForm(prefix='otp')
    otp_requested_for = request.GET.get('email', '').strip().lower()

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'request_otp':
            request_form = ForgotPasswordRequestForm(request.POST, prefix='request')
            if request_form.is_valid():
                email = request_form.cleaned_data['email']
                otp_requested_for = email
                user = User.objects.filter(email__iexact=email, is_active=True).first()
                if user is not None:
                    ok, message = issue_password_reset_otp(user)
                    if ok:
                        set_flash(request, 'success', 'If an account exists for this email, an OTP has been sent.')
                    else:
                        otp_requested_for = ''
                        request_form.add_error(None, message)
                else:
                    set_flash(request, 'success', 'If an account exists for this email, an OTP has been sent.')
                otp_form = PasswordResetOTPForm(prefix='otp', initial={'email': email})
        elif action == 'reset_password':
            otp_form = PasswordResetOTPForm(request.POST, prefix='otp')
            otp_requested_for = request.POST.get('otp-email', '').strip().lower()
            if otp_form.is_valid():
                email = otp_form.cleaned_data['email']
                user = User.objects.filter(email__iexact=email, is_active=True).first()
                if user is None:
                    otp_form.add_error(None, 'Unable to reset the password. Please request a new OTP.')
                else:
                    valid, message = verify_password_reset_otp(user, otp_form.cleaned_data['otp'])
                    if not valid:
                        otp_form.add_error('otp', message)
                    else:
                        user.password_hash = make_password(otp_form.cleaned_data['new_password'])
                        user.save(update_fields=['password_hash'])
                        logout_session_user(request)
                        send_password_reset_success_email(user)
                        set_flash(request, 'success', 'Password updated successfully. Please log in with your new password.')
                        return redirect(LOGIN_PATHS[user.role])

    if otp_requested_for and not otp_form.is_bound:
        otp_form = PasswordResetOTPForm(prefix='otp', initial={'email': otp_requested_for})

    context = build_context(
        request,
        portal_url=LOGIN_PATHS.get(request.GET.get('portal'), '/login'),
        request_form=request_form,
        otp_form=otp_form,
        otp_requested_for=otp_requested_for,
    )
    return render_page(request, 'accounts/password_reset.html', context)


def doctor_join_view(request):
    join_form = DoctorRegistrationRequestForm(prefix='join')
    if request.method == 'POST':
        join_form = DoctorRegistrationRequestForm(request.POST, prefix='join')
        if join_form.is_valid():
            join_request = DoctorRegistrationRequest.objects.create(**join_form.build_request_payload())
            send_doctor_request_email(join_request)
            set_flash(request, 'success', 'Your doctor registration request has been sent for admin review.')
            return redirect('/doctor-join/')

    context = build_context(
        request,
        join_form=join_form,
        departments=Department.objects.order_by('name')[:8],
    )
    return render_page(request, 'accounts/doctor_join.html', context)


def modules_view(request):
    # Legacy bookmarks lead to the public home without advertising internal portals.
    return redirect('home')


def page_not_found(request, exception=None):
    if request.path.startswith('/api/'):
        from django.http import JsonResponse
        return JsonResponse({'detail': 'Not found.'}, status=404)
    response = render_page(request, '404.html', build_context(request, missing_page=True, page_area='/'))
    response.status_code = 404
    return response


def doctors_view(request):
    search_term = request.GET.get('q', '').strip()
    department_id = request.GET.get('department', '').strip()
    sort_key = request.GET.get('sort', 'name').strip()

    base_queryset = Doctor.objects.filter(user__is_active=True, is_listed=True).select_related('user', 'department')
    doctors = apply_doctor_filters(base_queryset, search_term=search_term, department_id=department_id, sort_key=sort_key)

    context = build_context(
        request,
        doctors=doctors,
        departments=Department.objects.order_by('name'),
        doctor_query=search_term,
        active_department=department_id,
        active_sort=sort_key,
        result_count=doctors.count(),
    )
    return render_page(request, 'public/doctors.html', context)


def departments_view(request):
    context = build_context(request, department_cards=build_department_cards())
    return render_page(request, 'public/departments.html', context)


def facilities_view(request):
    return render_page(request, 'public/facilities.html', build_context(request))


def appointments_view(request):
    app_user = get_session_user(request)
    patient_profile = fetch_patient_profile(app_user)
    doctor_queryset = Doctor.objects.filter(user__is_active=True, is_listed=True).select_related('user', 'department').order_by('department__name', 'user__username')
    selected_doctor_id = (request.POST.get('booking-doctor') or request.POST.get('selected_doctor_id') or request.GET.get('doctor') or '').strip()
    selected_doctor = doctor_queryset.filter(id=int(selected_doctor_id)).first() if selected_doctor_id.isascii() and selected_doctor_id.isdecimal() and len(selected_doctor_id) <= 10 else None
    hospital_profile = build_hospital_profile()

    next_url = safe_next_url(request, request.POST.get('next') or request.GET.get('next'), '/appointments/')
    active_tab = request.GET.get('auth', 'login')
    if active_tab not in {'login', 'register'}:
        active_tab = 'login'

    login_form = PortalLoginForm(prefix='login')
    register_form = PatientRegistrationForm(prefix='register')
    booking_form = AppointmentBookingForm(prefix='booking', doctor_queryset=doctor_queryset, patient_profile=patient_profile)
    if selected_doctor is not None and not booking_form.is_bound:
        booking_form.fields['doctor'].initial = selected_doctor.id

    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'login':
            active_tab = 'login'
            login_form = PortalLoginForm(request.POST, prefix='login')
            if app_user:
                return redirect(get_role_dashboard_url(app_user))
            user = sign_in(request, login_form, 'patient')
            if user:
                if selected_doctor is not None:
                    return redirect(f'/appointments/?doctor={selected_doctor.id}')
                return redirect(default_post_login_path(user, next_url))

        elif action == 'register':
            active_tab = 'register'
            register_form = PatientRegistrationForm(request.POST, prefix='register')
            if register_form.is_valid():
                user, patient_profile = create_patient_account(register_form.cleaned_data)
                send_registration_email(user)
                login_session_user(request, user)
                record_user_event(request, user, 'login')
                set_flash(request, 'success', 'Account created successfully. Complete your appointment request below.')
                if selected_doctor is not None:
                    return redirect(f'/appointments/?doctor={selected_doctor.id}')
                return redirect('/appointments/')

        elif action == 'book':
            if app_user is None or patient_profile is None:
                set_flash(request, 'error', 'Please sign in or register as a patient before booking an appointment.')
                return redirect(portal_login_url('/appointments/'))
            if app_user.role != 'patient':
                set_flash(request, 'error', 'Appointment booking is reserved for patient accounts.')
                return redirect(get_role_dashboard_url(app_user))

            booking_form = AppointmentBookingForm(
                request.POST,
                prefix='booking',
                doctor_queryset=doctor_queryset,
                patient_profile=patient_profile,
            )
            if booking_form.is_valid():
                scheduled_at = booking_form.cleaned_data['scheduled_at']
                selected_doctor = booking_form.cleaned_data['doctor']
                try:
                    appointment = appointment_service.book_patient_appointment(
                        patient_profile=patient_profile,
                        doctor=selected_doctor,
                        scheduled_at=scheduled_at,
                        reason=booking_form.cleaned_data['reason'],
                    )
                except appointment_service.AppointmentServiceError as exc:
                    booking_form.add_error('scheduled_at', str(exc))
                else:
                    update_patient_intake(patient_profile, booking_form.cleaned_data)
                    send_appointment_created_email(appointment)
                    set_flash(request, 'success', 'Your appointment request has been sent for confirmation.')
                    return redirect('/dashboard/patient/')

    patient_appointments = []
    if patient_profile is not None:
        patient_appointments = Appointment.objects.select_related('doctor__user', 'doctor__department').filter(patient=patient_profile).order_by('-scheduled_at')[:5]

    context = build_context(
        request,
        choose_doctor=(not app_user and request.method == 'GET' and not selected_doctor
                       and request.GET.get('auth') not in ('login', 'register')),
        booking_doctors=doctor_queryset,
        login_form=login_form,
        register_form=register_form,
        booking_form=booking_form,
        active_tab=active_tab,
        next_url=next_url,
        patient_profile=patient_profile,
        patient_appointments=patient_appointments,
        intake_ready=patient_profile_is_complete(patient_profile) and 'X' not in patient_profile.emergency_contact_phone,
        masked_contact=bool(patient_profile and 'X' in (patient_profile.emergency_contact_phone or '')),
        selected_doctor=selected_doctor,
        slot_calendar=build_doctor_slot_calendar(selected_doctor, hospital_profile),
    )
    return render_page(request, 'public/appointments.html', context)



@login_required
def dashboard(request):
    return redirect(get_role_dashboard_url(get_session_user(request)))


def invoices_with_balance():
    return Invoice.objects.annotate(
        received=Sum('payment__amount', default=0),
        balance=Greatest(F('total_amount') - F('received'), 0),
    )


@role_required('admin', 'staff')
def admin_dashboard(request):
    settings_map = get_system_settings_map()
    doctor_form = AdminDoctorAccountForm(prefix='doctor')
    department_form = AdminDepartmentForm(prefix='department')
    room_form = AdminRoomForm(prefix='room')
    system_settings_form = SystemSettingsForm(settings_map=settings_map, prefix='settings')

    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'create_doctor':
            doctor_form = AdminDoctorAccountForm(request.POST, prefix='doctor')
            if doctor_form.is_valid():
                create_doctor_account(doctor_form.cleaned_data)
                send_doctor_account_email(doctor_form.cleaned_data['email'], doctor_form.cleaned_data['full_name'], doctor_form.cleaned_data['password'])
                set_flash(request, 'success', 'Doctor account created successfully.')
                return redirect('/dashboard/admin/')

        elif action == 'create_department':
            department_form = AdminDepartmentForm(request.POST, prefix='department')
            if department_form.is_valid():
                Department.objects.create(
                    name=department_form.cleaned_data['name'],
                    description=department_form.cleaned_data['description'],
                )
                set_flash(request, 'success', 'Department added successfully.')
                return redirect('/dashboard/admin/')

        elif action == 'create_room':
            room_form = AdminRoomForm(request.POST, prefix='room')
            if room_form.is_valid():
                Room.objects.create(
                    room_number=room_form.cleaned_data['room_number'],
                    room_type=room_form.cleaned_data['room_type'],
                    status=room_form.cleaned_data['status'],
                    daily_rate=room_form.cleaned_data['daily_rate'],
                )
                set_flash(request, 'success', 'Facility room added successfully.')
                return redirect('/dashboard/admin/')

        elif action == 'save_settings':
            system_settings_form = SystemSettingsForm(request.POST, prefix='settings')
            if system_settings_form.is_valid():
                system_settings_form.save()
                clear_runtime_caches()
                set_flash(request, 'success', 'System settings updated successfully.')
                return redirect('/dashboard/admin/#admin-settings')

        elif action == 'approve_doctor_request':
            join_request = DoctorRegistrationRequest.objects.filter(id=request.POST.get('request_id'), status='pending').first()
            if join_request is not None:
                user, _doctor = create_doctor_account_from_request(join_request)
                join_request.status = 'approved'
                join_request.processed_at = timezone.now()
                join_request.save(update_fields=['status', 'processed_at'])
                send_doctor_request_approved_email(user)
                set_flash(request, 'success', 'Doctor request approved and account created successfully.')
            else:
                set_flash(request, 'error', 'Doctor request could not be approved.')
            return redirect('/dashboard/admin/#admin-requests')

        elif action == 'reject_doctor_request':
            join_request = DoctorRegistrationRequest.objects.filter(id=request.POST.get('request_id'), status='pending').first()
            if join_request is not None:
                join_request.status = 'rejected'
                join_request.processed_at = timezone.now()
                join_request.save(update_fields=['status', 'processed_at'])
                set_flash(request, 'success', 'Doctor request rejected.')
            else:
                set_flash(request, 'error', 'Doctor request could not be rejected.')
            return redirect('/dashboard/admin/#admin-requests')

    doctor_search = request.GET.get('doctor_search', '').strip()
    patient_search = request.GET.get('patient_search', '').strip()
    appointment_search = request.GET.get('appointment_search', '').strip()
    appointment_status_filter = request.GET.get('appointment_status', 'all').strip()
    department_filter = request.GET.get('department_filter', '').strip()
    request_status_filter = request.GET.get('request_status', 'all').strip()

    total_revenue = Payment.objects.aggregate(total=Sum('amount'))['total'] or 0
    total_invoice_value = Invoice.objects.aggregate(total=Sum('total_amount'))['total'] or 0
    all_patients_queryset = Patient.objects.select_related('user').order_by('-user__created_at')
    doctor_roster_queryset = Doctor.objects.select_related('user', 'department').order_by('department__name', 'user__username')
    appointment_queryset = Appointment.objects.select_related('patient__user', 'doctor__user', 'doctor__department').order_by('-scheduled_at')
    request_queryset = DoctorRegistrationRequest.objects.order_by('-created_at')

    if doctor_search:
        doctor_roster_queryset = doctor_roster_queryset.filter(
            Q(user__username__icontains=doctor_search)
            | Q(user__email__icontains=doctor_search)
            | Q(specialization__icontains=doctor_search)
            | Q(department__name__icontains=doctor_search)
        )
        request_queryset = request_queryset.filter(
            Q(full_name__icontains=doctor_search)
            | Q(email__icontains=doctor_search)
            | Q(specialization__icontains=doctor_search)
        )

    if department_filter.isdigit():
        doctor_roster_queryset = doctor_roster_queryset.filter(department_id=int(department_filter))

    if patient_search:
        all_patients_queryset = all_patients_queryset.filter(
            Q(user__username__icontains=patient_search)
            | Q(user__email__icontains=patient_search)
            | Q(user__phone__icontains=patient_search)
        )

    if appointment_search:
        appointment_queryset = appointment_queryset.filter(
            Q(patient__user__username__icontains=appointment_search)
            | Q(doctor__user__username__icontains=appointment_search)
            | Q(doctor__department__name__icontains=appointment_search)
            | Q(reason__icontains=appointment_search)
        )

    valid_appointment_filters = {'all', 'pending', 'confirmed', 'completed', 'cancelled'}
    if appointment_status_filter not in valid_appointment_filters:
        appointment_status_filter = 'all'
    if appointment_status_filter != 'all':
        appointment_queryset = appointment_queryset.filter(status=appointment_status_filter)

    valid_request_filters = {'all', 'pending', 'approved', 'rejected'}
    if request_status_filter not in valid_request_filters:
        request_status_filter = 'all'
    if request_status_filter != 'all':
        request_queryset = request_queryset.filter(status=request_status_filter)

    doctor_roster_page, doctor_roster_pagination = paginate_for_template(
        doctor_roster_queryset,
        request,
        'doctor_page',
        per_page=6,
        anchor='doctor-accounts',
    )
    patient_directory_page, patient_directory_pagination = paginate_for_template(
        all_patients_queryset,
        request,
        'patient_page',
        per_page=6,
        anchor='admin-settings',
    )
    appointment_page, appointment_pagination = paginate_for_template(
        appointment_queryset,
        request,
        'appointment_page',
        per_page=6,
        anchor='admin-patients',
    )
    request_page, request_pagination = paginate_for_template(
        request_queryset,
        request,
        'request_page',
        per_page=6,
        anchor='admin-requests',
    )
    activity_page, activity_pagination = paginate_for_template(
        LoginEvent.objects.select_related('user').order_by('-created_at'),
        request,
        'activity_page',
        per_page=6,
        anchor='admin-requests',
    )

    rooms = Room.with_occupancy().order_by('room_number')
    room_count = rooms.count()
    room_state = request.GET.get('room_state', 'all')
    room_options = ['all', 'available', 'occupied', 'maintenance', 'unavailable']
    if room_state not in room_options:
        room_state = 'all'
    visible_rooms = rooms if room_state == 'all' else rooms.filter(operational_status=room_state)
    room_roster, room_pages = paginate_for_template(
        visible_rooms, request, 'room_page', per_page=10, anchor='room-roster')
    active_admissions, admission_pages = paginate_for_template(
        Admission.objects.select_related('patient__user', 'doctor__user', 'room')
        .filter(status='admitted', discharged_at__isnull=True).order_by('-admitted_at', '-pk'),
        request, 'admission_page', per_page=6, anchor='active-admissions')
    unpaid = invoices_with_balance().filter(status__in=['unpaid', 'partial'])
    open_invoices, invoice_pages = paginate_for_template(
        unpaid.select_related('patient__user').order_by('-created_at', '-pk'), request, 'invoice_page', anchor='open-invoices')
    recent_payments, payment_pages = paginate_for_template(
        Payment.objects.select_related('invoice__patient__user').order_by('-paid_at', '-pk'),
        request, 'payment_page', anchor='payment-history')
    recent_records, record_pages = paginate_for_template(
        MedicalRecord.objects.select_related('patient__user', 'doctor__user').order_by('-created_at', '-pk'),
        request, 'record_page', anchor='clinical-records')
    recent_prescriptions, rx_pages = paginate_for_template(
        Prescription.objects.select_related('patient__user', 'doctor__user').order_by('-issued_date', '-pk'),
        request, 'rx_page', anchor='clinical-prescriptions')
    department_cards = build_department_cards()
    room_snapshot = build_room_type_snapshot()
    from apps.operations.models import Ticket
    today = timezone.localdate()
    visits_today = Appointment.objects.filter(scheduled_at__date=today).exclude(status='cancelled')
    desk_queue = Ticket.objects.filter(day=today, status__in=['serving', 'called', 'waiting']).select_related(
        'patient__user', 'doctor__user').order_by('number')
    appointment_total = Appointment.objects.count()
    appointment_status_counts = {
        'pending': Appointment.objects.filter(status='pending').count(),
        'confirmed': Appointment.objects.filter(status='confirmed').count(),
        'completed': Appointment.objects.filter(status='completed').count(),
        'cancelled': Appointment.objects.filter(status='cancelled').count(),
    }
    department_max = max((item['doctor_total'] for item in department_cards), default=1)
    room_max = max((item['total'] for item in room_snapshot), default=1)

    context = build_context(
        request,
        doctor_count=Doctor.objects.count(),
        patient_count=Patient.objects.count(),
        department_count=Department.objects.count(),
        room_count=room_count,
        desk_queue=desk_queue[:5],
        waiting_now=desk_queue.filter(status='waiting').count(),
        visits_today=visits_today.count(),
        confirmed_today=visits_today.filter(status='confirmed').count(),
        rooms_free=rooms.filter(operational_status='available').count(),
        outstanding=unpaid.aggregate(amount=Sum('balance', default=0))['amount'],
        appointment_count=appointment_total,
        record_count=MedicalRecord.objects.count(),
        prescription_count=Prescription.objects.count(),
        payment_count=Payment.objects.count(),
        admission_count=Admission.objects.filter(status='admitted', discharged_at__isnull=True).count(),
        open_invoice_count=Invoice.objects.filter(status__in=['unpaid', 'partial']).count(),
        total_revenue=total_revenue,
        collection_rate=round((total_revenue / total_invoice_value) * 100) if total_invoice_value else 0,
        completion_rate=round((appointment_status_counts['completed'] / appointment_total) * 100) if appointment_total else 0,
        occupancy_rate=round(100 * rooms.filter(has_admission=True).count() / room_count) if room_count else 0,
        doctor_form=doctor_form,
        department_form=department_form,
        room_form=room_form,
        system_settings_form=system_settings_form,
        recent_appointments=appointment_page.object_list,
        appointment_pagination=appointment_pagination,
        active_admissions=active_admissions,
        open_invoices=open_invoices,
        room_pages=room_pages,
        admission_pages=admission_pages,
        invoice_pages=invoice_pages,
        payment_pages=payment_pages,
        record_pages=record_pages,
        rx_pages=rx_pages,
        doctor_roster=doctor_roster_page.object_list,
        doctor_roster_pagination=doctor_roster_pagination,
        patient_directory=patient_directory_page.object_list,
        patient_directory_pagination=patient_directory_pagination,
        room_state=room_state, room_options=room_options,
        room_roster=room_roster,
        department_cards=department_cards,
        recent_records=attach_record_files(recent_records),
        recent_prescriptions=attach_prescription_items(recent_prescriptions),
        recent_payments=recent_payments,
        doctor_search=doctor_search,
        patient_search=patient_search,
        appointment_search=appointment_search,
        appointment_status_filter=appointment_status_filter,
        department_filter=department_filter,
        request_status_filter=request_status_filter,
        appointment_status_bands=build_status_bands(
            appointment_total,
            appointment_status_counts,
            [('pending', 'Pending'), ('confirmed', 'Confirmed'), ('completed', 'Completed'), ('cancelled', 'Cancelled')],
        ),
        department_bands=[
            {
                'name': item['department'].name,
                'count': item['doctor_total'],
                'share': round((item['doctor_total'] / department_max) * 100) if department_max else 0,
                'description': item['department'].description,
            }
            for item in department_cards[:6]
        ],
        room_capacity_bands=[
            {
                'name': item['name'],
                'available': item['available'],
                'total': item['total'],
                'share': round((item['available'] / item['total']) * 100) if item['total'] else 0,
                'weight': round((item['total'] / room_max) * 100) if room_max else 0,
            }
            for item in room_snapshot[:6]
        ],
        doctor_requests=request_page.object_list,
        request_pagination=request_pagination,
        login_events=activity_page.object_list,
        activity_pagination=activity_pagination,
        pending_doctor_requests=DoctorRegistrationRequest.objects.filter(status='pending').count(),
        login_events_today=LoginEvent.objects.filter(created_at__date=timezone.localdate(), event_type='login').count(),
    )
    return render_page(request, 'dashboards/admin/overview.html', context)


@role_required('admin', 'staff')
def admin_patient_detail(request, patient_id):
    patient_profile = Patient.objects.select_related('user').filter(id=patient_id).first()
    if patient_profile is None:
        set_flash(request, 'error', 'Patient profile was not found.')
        return redirect('/dashboard/admin/#admin-patients')

    patient_form = AdminPatientProfileForm(instance=patient_profile, prefix='patient')
    if request.method == 'POST' and request.POST.get('action') == 'update_patient':
        patient_form = AdminPatientProfileForm(request.POST, instance=patient_profile, prefix='patient')
        if patient_form.is_valid():
            patient_form.save()
            set_flash(request, 'success', 'Patient profile updated successfully.')
            return redirect(f'/dashboard/admin/patients/{patient_profile.id}/')

    appointments, visit_pages = paginate_for_template(
        Appointment.objects.select_related('doctor__user', 'doctor__department').filter(patient=patient_profile).order_by('-scheduled_at', '-pk'),
        request, 'visit_page', per_page=10, anchor='visits')
    records, record_pages = paginate_for_template(
        MedicalRecord.objects.select_related('doctor__user').filter(patient=patient_profile).order_by('-created_at', '-pk'),
        request, 'record_page', per_page=10, anchor='records')
    prescriptions, rx_pages = paginate_for_template(
        Prescription.objects.select_related('doctor__user').filter(patient=patient_profile).order_by('-issued_date', '-id'),
        request, 'rx_page', per_page=10, anchor='prescriptions')
    invoices, invoice_pages = paginate_for_template(
        invoices_with_balance().select_related('appointment__doctor__user').filter(patient=patient_profile).order_by('-created_at', '-pk'),
        request, 'invoice_page', per_page=10, anchor='billing')
    admissions, admission_pages = paginate_for_template(
        Admission.objects.select_related('doctor__user', 'room').filter(patient=patient_profile).order_by('-admitted_at', '-pk'),
        request, 'admission_page', per_page=6, anchor='admissions')
    linked_doctors, doctor_pages = paginate_for_template(
        Doctor.objects.select_related('user', 'department').filter(appointment__patient=patient_profile).distinct().order_by('department__name', 'user__username'),
        request, 'doctor_page', per_page=8, anchor='linked-doctors')

    context = build_context(
        request,
        visit_pages=visit_pages,
        record_pages=record_pages,
        rx_pages=rx_pages,
        invoice_pages=invoice_pages,
        admission_pages=admission_pages,
        doctor_pages=doctor_pages,
        patient_detail=patient_profile,
        patient_form=patient_form,
        patient_appointments=appointments,
        patient_records_admin=attach_record_files(records),
        patient_prescriptions_admin=attach_prescription_items(prescriptions),
        patient_invoices_admin=invoices,
        patient_admissions_admin=admissions,
        patient_linked_doctors=linked_doctors,
        appointment_total=Appointment.objects.filter(patient=patient_profile).count(),
        record_total=MedicalRecord.objects.filter(patient=patient_profile).count(),
        prescription_total=Prescription.objects.filter(patient=patient_profile).count(),
        open_invoice_total=Invoice.objects.filter(patient=patient_profile, status__in=['unpaid', 'partial']).count(),
    )
    return render_page(request, 'dashboards/admin/patient_detail.html', context)


@role_required('admin', 'staff')
def admin_doctor_detail(request, doctor_id):
    doctor_profile = Doctor.objects.select_related('user', 'department').filter(id=doctor_id).first()
    if doctor_profile is None:
        set_flash(request, 'error', 'Doctor profile was not found.')
        return redirect('/dashboard/admin/#doctor-accounts')

    doctor_form = AdminDoctorProfileForm(instance=doctor_profile, prefix='doctor')
    if request.method == 'POST' and request.POST.get('action') == 'update_doctor':
        doctor_form = AdminDoctorProfileForm(request.POST, instance=doctor_profile, prefix='doctor')
        if doctor_form.is_valid():
            doctor_form.save()
            set_flash(request, 'success', 'Doctor profile updated successfully.')
            return redirect(f'/dashboard/admin/doctors/{doctor_profile.id}/')

    appointments, visit_pages = paginate_for_template(
        Appointment.objects.select_related('patient__user').filter(doctor=doctor_profile).order_by('-scheduled_at', '-pk'),
        request, 'visit_page', per_page=10, anchor='visits')
    patients, patient_pages = paginate_for_template(
        Patient.objects.select_related('user').filter(appointment__doctor=doctor_profile).distinct().order_by('user__username'),
        request, 'patient_page', per_page=10, anchor='linked-patients')
    records, record_pages = paginate_for_template(
        MedicalRecord.objects.select_related('patient__user').filter(doctor=doctor_profile).order_by('-created_at', '-pk'),
        request, 'record_page', per_page=10, anchor='records')
    prescriptions, rx_pages = paginate_for_template(
        Prescription.objects.select_related('patient__user').filter(doctor=doctor_profile).order_by('-issued_date', '-id'),
        request, 'rx_page', per_page=10, anchor='prescriptions')
    admissions, admission_pages = paginate_for_template(
        Admission.objects.select_related('patient__user', 'room').filter(doctor=doctor_profile).order_by('-admitted_at', '-pk'),
        request, 'admission_page', per_page=6, anchor='admissions')

    context = build_context(
        request,
        visit_pages=visit_pages,
        patient_pages=patient_pages,
        record_pages=record_pages,
        rx_pages=rx_pages,
        admission_pages=admission_pages,
        doctor_detail=doctor_profile,
        doctor_edit_form=doctor_form,
        doctor_appointments_admin=appointments,
        doctor_patients_admin=patients,
        doctor_records_admin=attach_record_files(records),
        doctor_prescriptions_admin=attach_prescription_items(prescriptions),
        doctor_admissions_admin=admissions,
        patient_total=Patient.objects.filter(appointment__doctor=doctor_profile).distinct().count(),
        appointment_total=Appointment.objects.filter(doctor=doctor_profile).count(),
        completed_total=Appointment.objects.filter(doctor=doctor_profile, status='completed').count(),
        record_total=MedicalRecord.objects.filter(doctor=doctor_profile).count(),
        prescription_total=Prescription.objects.filter(doctor=doctor_profile).count(),
    )
    return render_page(request, 'dashboards/admin/doctor_detail.html', context)


@role_required('doctor')
def doctor_dashboard(request):
    app_user = get_session_user(request)
    doctor_profile = fetch_doctor_profile(app_user)
    if doctor_profile is None:
        set_flash(request, 'error', 'This doctor account does not have an active clinical profile yet.')
        return redirect('/modules/')

    profile_form = DoctorSelfProfileForm(instance=doctor_profile, prefix='profile')
    record_form = DoctorRecordForm(doctor_profile, prefix='record')
    prescription_form = DoctorPrescriptionForm(doctor_profile, prefix='prescription')

    def selected(queryset, key):
        value = request.GET.get(key, '')
        if not value:
            return None
        if value.isascii() and value.isdecimal() and len(value) <= 10:
            item = queryset.filter(pk=int(value)).first()
            if item:
                return item
        raise Http404

    linked_patients_queryset = Patient.objects.select_related('user').filter(
        appointment__doctor=doctor_profile
    ).distinct().order_by('user__username', 'pk')
    care_patient = selected(linked_patients_queryset, 'care_patient')

    def scope_form(form):
        if care_patient:
            for key in ('patient', 'appointment', 'record'):
                if key in form.fields:
                    field = form.fields[key]
                    field.queryset = field.queryset.filter(pk=care_patient.pk) if key == 'patient' else field.queryset.filter(patient=care_patient)
        return form

    scope_form(record_form)
    scope_form(prescription_form)
    chart_path = '/dashboard/doctor/' + (f'?care_patient={care_patient.pk}' if care_patient else '')

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'update_profile':
            profile_form = DoctorSelfProfileForm(request.POST, instance=doctor_profile, prefix='profile')
            if profile_form.is_valid():
                profile_form.save()
                set_flash(request, 'success', 'Doctor profile updated successfully.')
                return redirect('/dashboard/doctor/#doctor-profile')

        elif action == 'appointment_state':
            visit_id = request.POST.get('appointment_id', '')
            if not visit_id.isascii() or not visit_id.isdecimal() or len(visit_id) > 10:
                set_flash(request, 'error', 'Select an appointment from your queue.')
                return redirect('/dashboard/doctor/#doctor-queue')
            appointment = Appointment.objects.filter(id=visit_id, doctor=doctor_profile).select_related('patient').first()
            status = request.POST.get('status')
            if appointment and status in {'confirmed', 'completed', 'cancelled'}:
                try:
                    appointment_service.transition_appointment_status(
                        appointment,
                        status,
                        invoice_amount=doctor_profile.consultation_fee,
                    )
                except appointment_service.AppointmentServiceError as exc:
                    set_flash(request, 'error', str(exc))
                else:
                    send_appointment_status_email(appointment)
                    set_flash(request, 'success', 'Appointment status updated successfully.')
                    return redirect('/dashboard/doctor/#doctor-queue')
            else:
                set_flash(request, 'error', 'Unable to update appointment status.')
            return redirect('/dashboard/doctor/#doctor-queue')

        elif action == 'record':
            record_form = DoctorRecordForm(doctor_profile, request.POST, request.FILES, prefix='record')
            if scope_form(record_form).is_valid():
                record = MedicalRecord.objects.create(
                    patient=record_form.cleaned_data['patient'],
                    doctor=doctor_profile,
                    appointment=record_form.cleaned_data.get('appointment'),
                    diagnosis=record_form.cleaned_data['diagnosis'],
                    symptoms=record_form.cleaned_data['symptoms'],
                    notes=record_form.cleaned_data['notes'],
                    created_at=timezone.now(),
                )
                save_record_attachment(record, record_form.cleaned_data.get('report_file'))
                send_record_email(record)
                set_flash(request, 'success', 'Medical record saved successfully.')
                return redirect(chart_path + '#doctor-records')

        elif action == 'prescription':
            prescription_form = DoctorPrescriptionForm(doctor_profile, request.POST, prefix='prescription')
            if scope_form(prescription_form).is_valid():
                record = prescription_form.cleaned_data['record']
                prescription = Prescription.objects.create(
                    record=record,
                    patient=record.patient,
                    doctor=doctor_profile,
                    issued_date=prescription_form.cleaned_data['issued_date'],
                    notes=prescription_form.cleaned_data['notes'],
                )
                PrescriptionItem.objects.create(
                    prescription=prescription,
                    medicine_name=prescription_form.cleaned_data['medicine_name'],
                    dosage=prescription_form.cleaned_data['dosage'],
                    frequency=prescription_form.cleaned_data['frequency'],
                    duration_days=prescription_form.cleaned_data['duration_days'],
                    instructions=prescription_form.cleaned_data['instructions'],
                )
                send_prescription_email(prescription)
                set_flash(request, 'success', 'Prescription issued successfully.')
                return redirect(chart_path + '#doctor-prescriptions')


    dashboard_search = request.GET.get('dashboard_search', '').strip()
    pending_requests_queryset = Appointment.objects.select_related('patient__user').filter(doctor=doctor_profile, status='pending').order_by('scheduled_at')
    today_queue_queryset = Appointment.objects.select_related('patient__user').filter(doctor=doctor_profile, status='confirmed').order_by('scheduled_at')
    recent_appointments_queryset = Appointment.objects.select_related('patient__user').filter(doctor=doctor_profile).order_by('-scheduled_at')
    recent_records_queryset = MedicalRecord.objects.select_related('patient__user').filter(doctor=doctor_profile).order_by('-created_at')
    recent_prescriptions_queryset = Prescription.objects.select_related('patient__user').filter(doctor=doctor_profile).order_by('-issued_date', '-id')

    from apps.operations.models import EmergencyCase, LabOrder, NursingTask, Ticket

    today = timezone.localdate()
    daily = recent_appointments_queryset.filter(
        scheduled_at__date=today, status__in=['confirmed', 'completed']
    ).select_related('ticket').order_by('scheduled_at', 'pk')
    day_visits, day_pages = paginate_for_template(
        daily, request, 'day_page', per_page=8, anchor='doctor-overview')
    live_tickets = Ticket.objects.filter(
        doctor=doctor_profile, day=today, status__in=['waiting', 'called', 'serving']
    ).select_related('patient__user').order_by('number')

    patient_total = linked_patients_queryset.count()
    if care_patient:
        recent_appointments_queryset = recent_appointments_queryset.filter(patient=care_patient)
        recent_records_queryset = recent_records_queryset.filter(patient=care_patient)
        recent_prescriptions_queryset = recent_prescriptions_queryset.filter(patient=care_patient)

    if request.method == 'GET':
        visit = selected(record_form.fields['appointment'].queryset, 'visit')
        if visit:
            record_form.initial.update(patient=visit.patient_id, appointment=visit.pk)
        elif care_patient and record_form.fields['patient'].queryset.filter(pk=care_patient.pk).exists():
            record_form.initial['patient'] = care_patient.pk
        chart_record = selected(prescription_form.fields['record'].queryset, 'chart_record')
        if chart_record:
            prescription_form.initial['record'] = chart_record.pk

    if dashboard_search:
        pending_requests_queryset = pending_requests_queryset.filter(
            Q(patient__user__username__icontains=dashboard_search)
            | Q(patient__user__email__icontains=dashboard_search)
            | Q(reason__icontains=dashboard_search)
        )
        today_queue_queryset = today_queue_queryset.filter(
            Q(patient__user__username__icontains=dashboard_search)
            | Q(patient__user__email__icontains=dashboard_search)
            | Q(reason__icontains=dashboard_search)
        )
        recent_appointments_queryset = recent_appointments_queryset.filter(
            Q(patient__user__username__icontains=dashboard_search)
            | Q(patient__user__email__icontains=dashboard_search)
            | Q(reason__icontains=dashboard_search)
        )
        recent_records_queryset = recent_records_queryset.filter(
            Q(patient__user__username__icontains=dashboard_search)
            | Q(diagnosis__icontains=dashboard_search)
            | Q(notes__icontains=dashboard_search)
        )
        recent_prescriptions_queryset = recent_prescriptions_queryset.filter(
            Q(patient__user__username__icontains=dashboard_search)
            | Q(notes__icontains=dashboard_search)
            | Q(id__in=PrescriptionItem.objects.filter(medicine_name__icontains=dashboard_search).values_list('prescription_id', flat=True))
        )
        linked_patients_queryset = linked_patients_queryset.filter(
            Q(user__username__icontains=dashboard_search)
            | Q(user__email__icontains=dashboard_search)
            | Q(user__phone__icontains=dashboard_search)
        )

    pending_requests, pending_pages = paginate_for_template(
        pending_requests_queryset.order_by('scheduled_at', 'pk'), request, 'pending_page', anchor='doctor-queue')
    today_queue, confirmed_pages = paginate_for_template(
        today_queue_queryset.order_by('scheduled_at', 'pk'), request, 'confirmed_page', anchor='doctor-queue')
    recent_appointments, history_pages = paginate_for_template(
        recent_appointments_queryset.filter(status__in=['completed', 'cancelled']).order_by('-scheduled_at', '-pk'),
        request, 'history_page', anchor='doctor-history')
    record_page, record_pages = paginate_for_template(
        recent_records_queryset.order_by('-created_at', '-pk'), request, 'record_page', anchor='doctor-records')
    rx_page, prescription_pages = paginate_for_template(
        recent_prescriptions_queryset.order_by('-issued_date', '-pk'), request, 'rx_page', anchor='doctor-prescriptions')
    recent_records = attach_record_files(record_page)
    recent_prescriptions = attach_prescription_items(rx_page)
    linked_patients, people_pages = paginate_for_template(
        linked_patients_queryset, request, 'people_page', anchor='doctor-people')

    context = build_context(
        request,
        doctor_profile=doctor_profile,
        day_visits=day_visits,
        day_pages=day_pages,
        day_total=day_visits.paginator.count,
        day_done=daily.filter(status='completed').count(),
        live_tickets=live_tickets[:5],
        nursing_count=NursingTask.objects.filter(created_by=app_user, status__in=['assigned', 'started']).count(),
        lab_count=LabOrder.objects.filter(doctor=doctor_profile, status__in=['requested', 'accepted']).count(),
        emergency_count=EmergencyCase.objects.filter(doctor=doctor_profile, status__in=['arrived', 'attending']).count(),
        people_pages=people_pages,
        patient_total=patient_total,
        care_patient=care_patient,
        pending_pages=pending_pages,
        confirmed_pages=confirmed_pages,
        history_pages=history_pages,
        record_pages=record_pages,
        prescription_pages=prescription_pages,
        pending_requests=pending_requests,
        today_queue=today_queue,
        doctor_appointments=recent_appointments,
        doctor_records=recent_records,
        doctor_prescriptions=recent_prescriptions,
        linked_patients=linked_patients,
        dashboard_search=dashboard_search,
        pending_count=Appointment.objects.filter(doctor=doctor_profile, status='pending').count(),
        queue_count=Appointment.objects.filter(doctor=doctor_profile, status='confirmed').count(),
        completed_count=Appointment.objects.filter(doctor=doctor_profile, status='completed').count(),
        record_count=MedicalRecord.objects.filter(doctor=doctor_profile).count(),
        prescription_count=Prescription.objects.filter(doctor=doctor_profile).count(),
        profile_form=profile_form,
        record_form=record_form,
        prescription_form=prescription_form,
    )
    return render_page(request, 'dashboards/doctor.html', context)


@role_required('patient')
def patient_dashboard(request):
    app_user = get_session_user(request)
    patient_profile = fetch_patient_profile(app_user)
    if patient_profile is None:
        set_flash(request, 'error', 'This patient account is missing a profile. Please register again from the booking page.')
        return redirect('/appointments/?auth=register')

    profile_form = PatientSelfProfileForm(instance=patient_profile, prefix='profile')

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'update_profile':
            profile_form = PatientSelfProfileForm(request.POST, instance=patient_profile, prefix='profile')
            if profile_form.is_valid():
                profile_form.save()
                set_flash(request, 'success', 'Patient profile updated successfully.')
                return redirect('/dashboard/patient/#patient-profile')

        elif action == 'cancel_appointment':
            visit_id = request.POST.get('appointment_id', '')
            if not visit_id.isascii() or not visit_id.isdecimal() or len(visit_id) > 10:
                set_flash(request, 'error', 'Choose an appointment from your visits.')
                return redirect('/dashboard/patient/#patient-appointments')
            appointment = Appointment.objects.select_related('doctor__user', 'patient__user').filter(
                id=visit_id, patient=patient_profile).first()
            if appointment and appointment.status in ACTIVE_BOOKING_STATUSES:
                try:
                    appointment_service.transition_appointment_status(appointment, 'cancelled')
                except appointment_service.AppointmentServiceError as exc:
                    set_flash(request, 'error', str(exc))
                else:
                    send_appointment_status_email(appointment)
                    set_flash(request, 'success', 'Appointment request cancelled successfully.')
            else:
                set_flash(request, 'error', 'Only pending or confirmed appointments can be cancelled.')
            return redirect('/dashboard/patient/#patient-appointments')

    patient_doctor_ids = list(Appointment.objects.filter(patient=patient_profile).values_list('doctor_id', flat=True).distinct())
    visits = Appointment.objects.select_related('doctor__user', 'doctor__department').filter(patient=patient_profile)
    upcoming = Q(status__in=ACTIVE_BOOKING_STATUSES, scheduled_at__gte=timezone.now())
    next_appointment = visits.filter(upcoming).order_by('scheduled_at', 'pk').first()
    # Show the nearest active visits first, then the rest in reverse chronological order.
    ordered_visits = visits.annotate(
        upcoming_time=Case(When(upcoming, then=F('scheduled_at')), output_field=DateTimeField())
    ).order_by(F('upcoming_time').asc(nulls_last=True), '-scheduled_at', 'pk')
    visit_options = ['all', 'pending', 'confirmed', 'completed', 'cancelled']
    visit_status = request.GET.get('visit_status', 'all')
    if visit_status not in visit_options:
        visit_status = 'all'
    if visit_status != 'all':
        ordered_visits = ordered_visits.filter(status=visit_status)
    upcoming_appointments, visit_pages = paginate_for_template(
        ordered_visits, request, 'visit_page', anchor='patient-appointments')
    patient_record_queryset = MedicalRecord.objects.select_related('doctor__user').filter(
        patient=patient_profile, doctor_id__in=patient_doctor_ids).order_by('-created_at', '-pk')
    patient_prescription_queryset = Prescription.objects.select_related('doctor__user').filter(
        patient=patient_profile, doctor_id__in=patient_doctor_ids).order_by('-issued_date', '-pk')
    record_page, record_pages = paginate_for_template(
        patient_record_queryset, request, 'record_page', anchor='patient-records')
    rx_page, prescription_pages = paginate_for_template(
        patient_prescription_queryset, request, 'rx_page', anchor='patient-prescriptions')
    patient_records = attach_record_files(record_page)
    patient_prescriptions = attach_prescription_items(rx_page)
    from apps.operations.models import Ticket
    my_tokens = Ticket.objects.select_related('doctor__user').filter(
        day=timezone.localdate(), patient=patient_profile, status__in=['waiting', 'called', 'serving'])
    invoices = invoices_with_balance().select_related('appointment__doctor__user').filter(
        patient=patient_profile).order_by('-created_at', '-pk')
    outstanding = invoices.filter(status__in=['unpaid', 'partial'])
    bills_open = request.GET.get('bill_state') == 'open'
    if bills_open:
        invoices = outstanding
    patient_invoices, invoice_pages = paginate_for_template(
        invoices, request, 'invoice_page', anchor='patient-billing')
    care_team = Doctor.objects.select_related('user', 'department').filter(
        id__in=patient_doctor_ids).order_by('department__name', 'user__username')

    context = build_context(
        request,
        patient_profile=patient_profile,
        profile_form=profile_form,
        profile_ready=patient_profile_is_complete(patient_profile),
        next_appointment=next_appointment,
        upcoming_appointments=upcoming_appointments,
        visit_pages=visit_pages,
        record_pages=record_pages,
        prescription_pages=prescription_pages,
        invoice_pages=invoice_pages,
        latest_record=patient_record_queryset.first(),
        latest_rx=patient_prescription_queryset.first(),
        patient_records=patient_records,
        patient_prescriptions=patient_prescriptions,
        patient_invoices=patient_invoices,
        bills_open=bills_open,
        patient_due=outstanding.aggregate(total=Sum('balance', default=0))['total'],
        my_tokens=my_tokens,
        visit_status=visit_status,
        visit_options=visit_options,
        care_team=care_team,
        pending_count=Appointment.objects.filter(patient=patient_profile, status='pending').count(),
        confirmed_count=Appointment.objects.filter(patient=patient_profile, status='confirmed').count(),
        record_count=patient_record_queryset.count(),
        prescription_count=patient_prescription_queryset.count(),
        report_count=RecordAttachment.objects.filter(record__patient=patient_profile, record__doctor_id__in=patient_doctor_ids).count(),
        open_invoice_count=Invoice.objects.filter(patient=patient_profile, status__in=['unpaid', 'partial']).count(),
    )
    return render_page(request, 'dashboards/patient.html', context)




@login_required
def record_attachment_download(request, attachment_id):
    app_user = get_session_user(request)
    attachment = RecordAttachment.objects.select_related('record__patient__user', 'record__doctor__user').filter(id=attachment_id).first()
    if attachment is None:
        set_flash(request, 'error', 'The requested report was not found.')
        return redirect(get_role_dashboard_url(app_user))
    if not user_can_view_record(app_user, attachment.record):
        set_flash(request, 'error', 'You do not have access to this report.')
        return redirect(get_role_dashboard_url(app_user))

    file_path = settings.MEDIA_ROOT / attachment.file_path
    if not file_path.exists():
        set_flash(request, 'error', 'The requested report file is no longer available.')
        return redirect(get_role_dashboard_url(app_user))
    return FileResponse(file_path.open('rb'), as_attachment=False, filename=attachment.file_name)


@login_required
def prescription_print(request, prescription_id):
    app_user = get_session_user(request)
    prescription = Prescription.objects.select_related(
        'patient__user',
        'doctor__user',
        'doctor__department',
        'record',
    ).filter(id=prescription_id).first()
    if prescription is None:
        set_flash(request, 'error', 'Prescription was not found.')
        return redirect(get_role_dashboard_url(app_user))
    if not user_can_view_prescription(app_user, prescription):
        set_flash(request, 'error', 'You do not have access to this prescription.')
        return redirect(get_role_dashboard_url(app_user))

    prescription.medication_items = attach_prescription_items([prescription])[0].medication_items
    pdf_content = build_prescription_pdf(build_hospital_profile(), prescription)
    response = HttpResponse(pdf_content, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="prescription-{prescription.id}.pdf"'
    response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    return response


@login_required
def invoice_print(request, invoice_id):
    app_user = get_session_user(request)
    invoice = Invoice.objects.select_related(
        'patient__user',
        'appointment__doctor__user',
        'appointment__doctor__department',
    ).filter(id=invoice_id).first()
    if invoice is None:
        set_flash(request, 'error', 'Invoice was not found.')
        return redirect(get_role_dashboard_url(app_user))
    if not user_can_view_invoice(app_user, invoice):
        set_flash(request, 'error', 'You do not have access to this invoice.')
        return redirect(get_role_dashboard_url(app_user))

    payments = list(Payment.objects.filter(invoice=invoice).order_by('-paid_at'))
    total_paid = sum(payment.amount for payment in payments)
    pdf_content = build_invoice_pdf(build_hospital_profile(), invoice, payments, total_paid, max(invoice.total_amount - total_paid, 0))
    response = HttpResponse(pdf_content, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="invoice-{invoice.id}.pdf"'
    response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    return response

def accounts_view(request):
    return redirect('/dashboard/')


def patients_view(request):
    return redirect('/dashboard/patient/' if get_session_user(request) else '/appointments/?auth=register')


def records_view(request):
    return redirect('/dashboard/')


def prescriptions_view(request):
    return redirect('/dashboard/')


def billing_view(request):
    return redirect('/dashboard/')
