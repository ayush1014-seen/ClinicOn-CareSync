from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db.models import Max
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.patients.models import Patient
from .models import (Activity, BloodUnit, EmergencyCase, LabOrder, MedicineLot, Notice,
                     NursingTask, StockMovement, Ticket, Trip, Vehicle)


def notify(recipient, subject, body, **kwargs):
    return Notice.objects.create(recipient=recipient, subject=subject, body=body, **kwargs)


def appointment_changed(visit):
    if visit.status == 'confirmed':
        when = timezone.localtime(visit.scheduled_at)
        notify(visit.patient.user, 'Appointment reminder',
               f'{visit.doctor.user.username} on {when:%d %b %Y at %H:%M}.',
               reminder_for=visit, due=max(timezone.now(), when - timedelta(days=1)))
    if visit.status in ('cancelled', 'completed'):
        Notice.objects.filter(reminder_for=visit, read_at=None).delete()
        Ticket.objects.filter(appointment=visit, status__in=['waiting', 'called', 'serving']).update(
            status=visit.status, updated_at=timezone.now())
    notify(visit.patient.user, f'Appointment {visit.status}', f'Visit #{visit.pk} with {visit.doctor.user.username}.')


def audit(area, user, obj, event):
    Activity.objects.create(area=area, actor=user, entry_id=obj.pk, event=event)


def check_in(data, user):
    visit = data.get('appointment')
    if visit:
        visit = Appointment.objects.select_for_update().filter(
            pk=visit.pk, status='confirmed', scheduled_at__date=timezone.localdate()).first()
        if not visit:
            raise ValidationError('The visit has changed. Refresh the list.')
        patient, doctor = visit.patient, visit.doctor
    else:
        patient, doctor = data['patient'], data['doctor']
    today = timezone.localdate()
    last = Ticket.objects.filter(day=today).aggregate(last=Max('number'))['last'] or 0
    obj = Ticket.objects.create(patient=patient, doctor=doctor, appointment=visit, number=last+1,
                                day=today, created_by=user)
    notify(patient.user, f'Token {obj.number:03d}', f'Checked in for {doctor.user.username}.')
    return obj


def move_stock(data, user):
    lot = MedicineLot.objects.select_for_update().get(pk=data['lot'].pk)
    issue = data['direction'] == 'issue'
    item = data.get('item')
    if issue and item.medicine_name.casefold().strip() != lot.medicine.casefold().strip():
        raise ValidationError('The prescribed medicine must match the chosen lot.')
    if data['direction'] != 'remove' and lot.expiry < timezone.localdate():
        raise ValidationError('Expired lots can only be removed from stock.')
    delta = data['quantity'] * (1 if data['direction'] == 'receive' else -1)
    if lot.quantity + delta < 0:
        raise ValidationError('Insufficient stock in this batch.')
    StockMovement.objects.create(lot=lot, item=item, delta=delta, reason=data['reason'], created_by=user)
    lot.quantity += delta
    lot.save(update_fields=['quantity', 'updated_at'])
    if issue:
        notify(item.prescription.patient.user, 'Pharmacy update', f'Prescription #{item.prescription_id} item dispensed.')
    return lot


def create(area, action, form, user):
    data = form.cleaned_data
    if area == 'reception':
        obj = check_in(data, user)
    elif area == 'notifications':
        obj = notify(data['recipient'], data['subject'], data['body'], sender=user,
                     due=data.get('due') or timezone.now())
    elif action == 'stock':
        obj = move_stock(data, user)
    else:
        obj = form.save(commit=False)
        obj.created_by = user
        if isinstance(obj, Trip):
            if not Vehicle.objects.filter(pk=obj.vehicle_id, status='available').update(
                    status='busy', updated_at=timezone.now()):
                raise ValidationError('Vehicle no longer available.')
        obj.save()
        if isinstance(obj, MedicineLot):
            StockMovement.objects.create(lot=obj, delta=obj.quantity, created_by=user, reason='Opening stock')
        if isinstance(obj, NursingTask):
            notify(obj.assignee, 'Nursing task assigned', f'Task #{obj.pk} is in your work list.')
            if obj.due > timezone.now():
                notify(obj.assignee, 'Nursing task due', f'Review task #{obj.pk} in your work list.', due=obj.due, task_reminder=obj)
        if isinstance(obj, EmergencyCase):
            notify(obj.doctor.user, 'Emergency intake assigned', f'Review case #{obj.pk} in emergency management.')
    audit(area, user, obj, action)
    return obj


# Each transition is checked again against the locked row before writing.
MOVES = {
    Ticket: {'waiting': ['called', 'cancelled'], 'called': ['serving', 'waiting', 'cancelled'],
             'serving': ['completed']},
    LabOrder: {'requested': ['accepted', 'cancelled'], 'accepted': ['reported', 'cancelled']},
    BloodUnit: {'available': ['reserved', 'discarded'], 'reserved': ['available', 'issued', 'discarded']},
    EmergencyCase: {'arrived': ['attending'], 'attending': ['closed']},
    NursingTask: {'assigned': ['started', 'cancelled'], 'started': ['completed']},
    Vehicle: {'available': ['maintenance'], 'maintenance': ['available']},
    Trip: {'dispatched': ['transporting', 'cancelled'], 'transporting': ['completed']},
}
CAPTIONS = {'called': 'Call', 'serving': 'Start visit', 'waiting': 'Return to queue',
            'completed': 'Complete', 'accepted': 'Accept', 'reported': 'Record report',
            'cancelled': 'Cancel', 'reserved': 'Reserve', 'available': 'Release',
            'discarded': 'Discard', 'issued': 'Record issue', 'attending': 'Start care',
            'closed': 'Close case', 'started': 'Start', 'maintenance': 'Maintenance',
            'transporting': 'Start trip', 'read': 'Mark read'}
PROMPTS = {(LabOrder, 'reported'): ('reference', 'Report reference', 100),
           (NursingTask, 'completed'): ('handover', 'Completion note', 250),
           (EmergencyCase, 'closed'): ('outcome', 'Outcome or handover', 160),
           (BloodUnit, 'reserved'): ('patient', 'Patient ID', 10)}


def actions(obj, user):
    if isinstance(obj, Notice):
        if obj.recipient_id == user.id and not obj.read_at and obj.due <= timezone.now():
            return ['read']
        return []
    if user.role == 'patient' or (user.role == 'doctor' and isinstance(obj, (LabOrder, NursingTask))):
        return []
    if isinstance(obj, NursingTask) and user.role == 'staff' and obj.assignee_id != user.id:
        return []
    moves = MOVES.get(type(obj), {}).get(getattr(obj, 'status', ''), [])
    if isinstance(obj, BloodUnit) and obj.expiry < timezone.localdate():
        return [m for m in moves if m == 'discarded']
    if isinstance(obj, Ticket) and obj.day != timezone.localdate():
        return [m for m in moves if m in ('cancelled', 'completed')]
    return moves


def advance(area, queryset, user, data):
    obj = queryset.select_related(None).select_for_update().filter(pk=positive_id(data.get('id'))).first()
    move = data.get('move')
    if not obj or move not in actions(obj, user) or data.get('previous') != getattr(obj, 'status', ''):
        raise ValidationError('Action unavailable. Refresh to see the current status.')
    prompt = PROMPTS.get((type(obj), move))
    if prompt:
        field, label, limit = prompt
        value = data.get('detail', '').strip()
        if not value or len(value) > limit:
            raise ValidationError(f'{label} is required (up to {limit} characters).')
        if field == 'patient':
            value = Patient.objects.filter(pk=positive_id(value), user__is_active=True).first()
            if not value:
                raise ValidationError('No active patient matches this ID.')
        setattr(obj, field, value)
    if isinstance(obj, Notice):
        obj.read_at = timezone.now()
    else:
        obj.status = move
    if isinstance(obj, Ticket) and move == 'called':
        notify(obj.patient.user, f'Token {obj.number:03d} called', f'Please check in with {obj.doctor.user.username}.')
    if isinstance(obj, BloodUnit) and move == 'available':
        obj.patient = None
    if isinstance(obj, LabOrder) and move == 'reported':
        for recipient in (obj.patient.user, obj.doctor.user):
            notify(recipient, 'Laboratory report registered', f'Order #{obj.pk}. Contact the laboratory for the report.')
    if isinstance(obj, Trip) and move in ('completed', 'cancelled'):
        Vehicle.objects.filter(pk=obj.vehicle_id, status='busy').update(status='available', updated_at=timezone.now())
    if isinstance(obj, NursingTask) and move in ('completed', 'cancelled'):
        Notice.objects.filter(task_reminder=obj, read_at=None).delete()
    obj.save()
    audit(area, user, obj, move)


def positive_id(value):
    value = str(value or '')
    if not value.isascii() or not value.isdecimal() or len(value) > 10:
        raise ValidationError('Enter a valid record number.')
    return int(value)

