from django.db.models import Q, F
from django.utils import timezone

from . import forms
from .models import (BloodUnit, EmergencyCase, LabOrder, MedicineLot, Notice, NursingTask,
                     StockMovement, Ticket, Trip, Vehicle)


# Navigation title, icon and purpose. The same registry controls the route allowlist.
AREAS = {
    'reception': ('Reception', 'group', 'Check in booked visits and walk-ins. Call the next token when the doctor is ready.'),
    'emergency': ('Emergency', 'pulse', 'Track arrivals, clinician assignments and handovers. This register does not contact emergency services.'),
    'nursing': ('Nursing', 'heart', 'Assign work to hospital staff and record completion notes.'),
    'ambulance': ('Ambulance', 'pin', 'Record dispatches after contacting the crew. Assignments here do not call or locate a vehicle.'),
    'pharmacy': ('Pharmacy', 'pill', 'Receive batches, review stock and record dispensing against prescription items.'),
    'laboratory': ('Laboratory', 'file', 'Track requests and register the reference supplied by the reporting laboratory.'),
    'blood-bank': ('Blood bank', 'heart', 'Register units and track reservations. Clinical checks and authorization take place outside this register.'),
    'reports': ('Reports', 'grid', 'Compare service activity, visits and collections by date.'),
    'notifications': ('Notifications', 'clock', 'In-app updates and reminders. Scheduled messages appear here when due.'),
}
FORMS = {
    'reception': [('create', 'Check in', forms.CheckIn)],
    'emergency': [('create', 'Register arrival', forms.EmergencyForm)],
    'nursing': [('create', 'Assign task', forms.TaskForm)],
    'ambulance': [('dispatch', 'Dispatch vehicle', forms.DispatchForm), ('create', 'Add vehicle', forms.VehicleForm)],
    'pharmacy': [('create', 'Add batch', forms.StockForm), ('stock', 'Update stock', forms.StockChange)],
    'laboratory': [('create', 'Request test', forms.LabForm)],
    'blood-bank': [('create', 'Register unit', forms.UnitForm)],
    'notifications': [('create', 'New message', forms.Message)],
}
TABLES = {
    Ticket: ('Tokens', ['Token', 'Patient', 'Doctor', 'Check-in']),
    LabOrder: ('Test requests', ['Order', 'Patient', 'Doctor', 'Report reference']),
    BloodUnit: ('Unit register', ['Unit', 'Group', 'Expiry', 'Patient']),
    NursingTask: ('Care tasks', ['Task', 'Patient', 'Assigned to', 'Due']),
    EmergencyCase: ('Case register', ['Case', 'Priority', 'Doctor', 'Arrival']),
    Vehicle: ('Fleet', ['Vehicle', 'Crew', 'Contact']),
    Trip: ('Journeys', ['Trip', 'Patient', 'Pickup', 'Destination']),
    MedicineLot: ('Inventory', ['Medicine', 'Batch', 'Expiry', 'Units']),
    StockMovement: ('Stock history', ['Medicine', 'Change', 'Reference', 'Recorded by']),
    Notice: ('Inbox', ['Message', 'From', 'Delivery']),
}
MODELS = {'reception': Ticket, 'laboratory': LabOrder, 'blood-bank': BloodUnit,
          'nursing': NursingTask, 'emergency': EmergencyCase, 'ambulance': Trip,
          'pharmacy': MedicineLot, 'notifications': Notice}
SEARCH = {
    Ticket: ['patient__user__username', 'doctor__user__username'],
    LabOrder: ['patient__user__username', 'service', 'reference'],
    NursingTask: ['patient__user__username', 'task', 'assignee__username'],
    BloodUnit: ['code', 'group', 'component'],
    EmergencyCase: ['patient__user__username', 'identifier', 'doctor__user__username'],
    Vehicle: ['registration', 'crew'], Trip: ['vehicle__registration', 'pickup', 'destination'],
    MedicineLot: ['medicine', 'batch'], StockMovement: ['lot__medicine', 'lot__batch', 'reason'],
    Notice: ['subject', 'body'],
}


def allowed(user):
    if user.role in ('admin', 'staff'):
        return list(AREAS)
    if user.role == 'doctor':
        return ['reception', 'emergency', 'nursing', 'laboratory', 'notifications']
    return ['notifications', 'reception']


def forms_for(area, user):
    if user.role in ('admin', 'staff') or (user.role == 'doctor' and area in ('laboratory', 'nursing')):
        return FORMS.get(area, [])
    return []


def tabs_for(area, user):
    if area == 'reports':
        return {}
    tabs = {'main': MODELS[area]}
    if area == 'ambulance':
        tabs['fleet'] = Vehicle
    if area == 'pharmacy':
        tabs['history'] = StockMovement
    if area == 'notifications' and user.role in ('admin', 'staff'):
        tabs['sent'] = Notice
    return tabs


def rows(model, user, tab):
    qs = model.objects.all()
    if model is Notice:
        qs = qs.select_related('sender', 'recipient')
        if tab == 'sent':
            return qs.filter(sender=user).order_by('-due', '-pk')
        return qs.filter(recipient=user, due__lte=timezone.now()).order_by('-due', '-pk')
    if model in (Ticket, EmergencyCase, LabOrder):
        qs = qs.select_related('patient__user', 'doctor__user')
        if user.role == 'doctor':
            qs = qs.filter(doctor__user=user)
        elif user.role == 'patient':
            qs = qs.filter(patient__user=user)
    if model is Ticket:
        return qs.order_by('-day', 'number')
    if model is NursingTask:
        qs = qs.select_related('patient__user', 'assignee')
        if user.role == 'doctor':
            qs = qs.filter(created_by=user)
        return qs.order_by('due', 'pk')
    if model is MedicineLot:
        return qs.order_by('expiry', 'pk')
    if model is BloodUnit:
        qs = qs.select_related('patient__user')
    if model is StockMovement:
        qs = qs.select_related('lot', 'created_by', 'item')
    if model is Trip:
        qs = qs.select_related('vehicle', 'patient__user')
    if model is EmergencyCase:
        return qs.order_by('priority', '-pk')
    return qs.order_by('-pk')


def filters(model):
    if model is Ticket:
        return ['today', 'waiting', 'called', 'serving', 'completed', 'cancelled']
    if model is Notice:
        return ['unread', 'read', 'scheduled']
    if model is MedicineLot:
        return ['low', 'expired', 'in stock']
    if model is StockMovement:
        return []
    if model is BloodUnit:
        return ['available', 'reserved', 'expired', 'discarded', 'issued']
    if model is NursingTask:
        return ['active', 'overdue', 'assigned', 'started', 'completed', 'cancelled']
    if model is EmergencyCase:
        return ['active', 'arrived', 'attending', 'closed']
    if model is LabOrder:
        return ['active', 'requested', 'accepted', 'reported', 'cancelled']
    if model is Vehicle:
        return ['available', 'busy', 'maintenance']
    return ['active', 'dispatched', 'transporting', 'completed', 'cancelled']


def filtered(qs, term, state):
    model = qs.model
    if term:
        query = Q()
        for field in SEARCH[model]:
            query |= Q(**{field + '__icontains': term})
        if term.isascii() and term.isdigit() and len(term) <= 9:
            query |= Q(pk=int(term))
            if model is Ticket:
                query |= Q(number=int(term))
        qs = qs.filter(query)
    if state not in filters(model):
        return qs
    now = timezone.now()
    today = timezone.localdate()
    if state == 'active':
        return qs.exclude(status__in=['completed', 'cancelled', 'closed', 'reported'])
    if state == 'today':
        return qs.filter(day=today)
    if state == 'overdue':
        return qs.filter(due__lt=now, status__in=['assigned', 'started'])
    if state == 'scheduled':
        return qs.filter(due__gt=now)
    if state in ('read', 'unread'):
        return qs.filter(read_at__isnull=(state == 'unread'), due__lte=now)
    if state == 'expired':
        qs = qs.filter(expiry__lt=today)
        return qs.exclude(status__in=['issued', 'discarded']) if model is BloodUnit else qs
    if state == 'low':
        return qs.filter(quantity__lte=F('reorder_at'), expiry__gte=today)
    if state == 'in stock':
        return qs.filter(quantity__gt=F('reorder_at'), expiry__gte=today)
    if model is BloodUnit and state in ('available', 'reserved'):
        qs = qs.filter(expiry__gte=today)
    return qs.filter(status=state)


def cells(obj, tab):
    now = timezone.now()
    today = timezone.localdate()
    stamp = lambda value: timezone.localtime(value).strftime('%d %b %Y, %H:%M')
    status = getattr(obj, 'status', '')
    patient = getattr(obj, 'patient', None)
    name = f'#{patient.pk} {patient}' if patient else '-'
    note = ''
    if isinstance(obj, Notice):
        values = [obj.subject, obj.recipient if tab == 'sent' else obj.sender or 'Hospital', stamp(obj.due)]
        note = obj.body
        status = 'scheduled' if obj.due > now else 'read' if obj.read_at else 'unread'
    elif isinstance(obj, Ticket):
        values = [f'{obj.number:03d}', name, obj.doctor.user, stamp(obj.created_at)]
        note = f'Visit #{obj.appointment_id}' if obj.appointment_id else 'Walk-in'
    elif isinstance(obj, MedicineLot):
        values = [obj.medicine, obj.batch, obj.expiry, obj.quantity]
        status = 'expired' if obj.expiry < today else 'low' if obj.quantity <= obj.reorder_at else 'in stock'
        note = f'Reorder at {obj.reorder_at} units'
    elif isinstance(obj, StockMovement):
        values = [obj.lot.medicine, f'{obj.delta:+d}', obj.reason, obj.created_by]
        note = obj.lot.batch + ' / ' + stamp(obj.created_at)
        status = 'dispensed' if obj.item_id else 'received' if obj.delta > 0 else 'removed'
    elif isinstance(obj, BloodUnit):
        values = [obj.code, obj.group, obj.expiry, name]
        note = obj.component
        if obj.expiry < today and status in ('available', 'reserved'):
            status = 'expired'
    elif isinstance(obj, LabOrder):
        values = [f'#{obj.pk} {obj.service}', name, obj.doctor.user, obj.reference or '-']
        note = stamp(obj.created_at)
    elif isinstance(obj, EmergencyCase):
        values = [f'#{obj.pk} ' + (name if patient else obj.identifier), obj.get_priority_display(),
                  obj.doctor.user, stamp(obj.created_at)]
        note = obj.notes + (' / ' + obj.outcome if obj.outcome else '')
    elif isinstance(obj, NursingTask):
        values = [obj.task, name, obj.assignee, stamp(obj.due)]
        note = obj.handover
        if obj.due < now and status in ('assigned', 'started'):
            status = 'overdue'
    elif isinstance(obj, Vehicle):
        values = [obj.registration, obj.crew, obj.contact]
    else:
        values = [obj.vehicle.registration, name, obj.pickup, obj.destination]
        note = stamp(obj.created_at)
    return values, status, note

