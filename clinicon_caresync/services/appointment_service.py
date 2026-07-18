from datetime import timedelta

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.billing.models import Invoice
from clinicon_caresync.forms import ACTIVE_BOOKING_STATUSES, get_system_setting_int


class AppointmentServiceError(Exception):
    pass


ALLOWED_APPOINTMENT_TRANSITIONS = {
    'pending': {'confirmed', 'cancelled'},
    'confirmed': {'completed', 'cancelled'},
    'completed': set(),
    'cancelled': set(),
}


def get_slot_minutes():
    return max(5, get_system_setting_int('appointment_slot_minutes', 30))


def _slot_key(doctor_id, scheduled_at):
    return f'clinicon:slot:{doctor_id}:{timezone.localtime(scheduled_at).strftime("%Y%m%d%H%M")}'


def _overlap_queryset(queryset, scheduled_at, slot_minutes):
    window = timedelta(minutes=max(slot_minutes - 1, 0))
    return queryset.filter(scheduled_at__gte=scheduled_at - window, scheduled_at__lte=scheduled_at + window)


@transaction.atomic
def book_patient_appointment(patient_profile, doctor, scheduled_at, reason):
    slot_minutes = get_slot_minutes()
    lock_key = _slot_key(doctor.id, scheduled_at)
    if not cache.add(lock_key, 'locked', timeout=120):
        raise AppointmentServiceError('This time slot is being reserved by another request. Please choose a different slot.')

    try:
        doctor_conflict = _overlap_queryset(
            Appointment.objects.filter(doctor=doctor, status__in=ACTIVE_BOOKING_STATUSES),
            scheduled_at,
            slot_minutes,
        ).exists()
        if doctor_conflict:
            raise AppointmentServiceError('This time slot is no longer available for the selected doctor.')

        patient_conflict = _overlap_queryset(
            Appointment.objects.filter(patient=patient_profile, status__in=ACTIVE_BOOKING_STATUSES),
            scheduled_at,
            slot_minutes,
        ).exists()
        if patient_conflict:
            raise AppointmentServiceError('You already have an active appointment that overlaps with this time.')

        return Appointment.objects.create(
            patient=patient_profile,
            doctor=doctor,
            scheduled_at=scheduled_at,
            status='pending',
            reason=reason,
            created_at=timezone.now(),
        )
    finally:
        cache.delete(lock_key)


@transaction.atomic
def transition_appointment_status(appointment, new_status, invoice_amount=None):
    current_status = appointment.status
    allowed_targets = ALLOWED_APPOINTMENT_TRANSITIONS.get(current_status, set())
    if new_status not in allowed_targets:
        raise AppointmentServiceError(f'Cannot move appointment from {current_status} to {new_status}.')

    appointment.status = new_status
    appointment.save(update_fields=['status'])
    invoice = None
    if new_status == 'completed':
        defaults = {
            'patient': appointment.patient,
            'total_amount': invoice_amount or 0,
            'status': 'unpaid',
            'created_at': timezone.now(),
        }
        invoice, _created = Invoice.objects.get_or_create(appointment=appointment, defaults=defaults)
    return appointment, invoice
