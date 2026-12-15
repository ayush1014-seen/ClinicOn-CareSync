from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.billing.models import Invoice
from apps.doctors.models import Doctor
from apps.patients.models import Patient
from clinicon_caresync.schedule import validate_visit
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


def _overlap_queryset(queryset, scheduled_at, slot_minutes):
    duration = timedelta(minutes=slot_minutes)
    return queryset.filter(scheduled_at__gt=scheduled_at - duration, scheduled_at__lt=scheduled_at + duration)


@transaction.atomic
def book_patient_appointment(patient_profile, doctor, scheduled_at, reason):
    # Serialize concurrent reservations on both resources, always in this order.
    doctor = Doctor.objects.select_for_update().select_related('user').filter(pk=doctor.pk).first()
    if doctor is None:
        raise AppointmentServiceError('This doctor is no longer available.')
    Patient.objects.select_for_update().get(pk=patient_profile.pk)
    slot_minutes = get_slot_minutes()
    try:
        validate_visit(doctor, scheduled_at, slot_minutes, get_system_setting_int('booking_lead_minutes', 30))
    except ValidationError as exc:
        raise AppointmentServiceError(exc.messages[0]) from exc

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


@transaction.atomic
def transition_appointment_status(appointment, new_status, invoice_amount=None):
    current_status = appointment.status
    allowed_targets = ALLOWED_APPOINTMENT_TRANSITIONS.get(current_status, set())
    if new_status not in allowed_targets:
        raise AppointmentServiceError(f'Cannot move appointment from {current_status} to {new_status}.')

    updated = Appointment.objects.filter(pk=appointment.pk, status=current_status).update(status=new_status)
    if not updated:
        raise AppointmentServiceError('This appointment changed. Refresh the page before trying again.')
    appointment.status = new_status
    invoice = None
    if new_status == 'completed':
        defaults = {
            'patient': appointment.patient,
            'total_amount': invoice_amount or 0,
            'status': 'unpaid',
            'created_at': timezone.now(),
        }
        invoice, _created = Invoice.objects.get_or_create(appointment=appointment, defaults=defaults)
    from apps.operations.workflows import appointment_changed
    appointment_changed(appointment)
    return appointment, invoice
