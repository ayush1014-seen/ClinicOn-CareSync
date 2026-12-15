from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.doctors.models import Doctor
from apps.patients.models import Patient
from apps.prescriptions.models import PrescriptionItem


class Entry(models.Model):
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Activity(models.Model):
    area = models.CharField(max_length=24, db_index=True)
    entry_id = models.PositiveIntegerField()
    actor = models.ForeignKey(User, on_delete=models.PROTECT)
    event = models.CharField(max_length=180)
    at = models.DateTimeField(auto_now_add=True)


class Ticket(Entry):
    patient = models.ForeignKey(Patient, on_delete=models.PROTECT)
    doctor = models.ForeignKey(Doctor, on_delete=models.PROTECT)
    appointment = models.OneToOneField(Appointment, null=True, blank=True, on_delete=models.PROTECT)
    day = models.DateField(default=timezone.localdate)
    number = models.PositiveIntegerField()
    status = models.CharField(max_length=16, default='waiting', db_index=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['day', 'number'], name='ops_ticket_number'),
            models.UniqueConstraint(fields=['day', 'patient', 'doctor'],
                condition=Q(status__in=['waiting', 'called', 'serving']), name='ops_active_visit'),
            models.UniqueConstraint(fields=['doctor', 'day'],
                condition=Q(status__in=['called', 'serving']), name='ops_one_in_service'),
        ]


class Notice(models.Model):
    sender = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name='+')
    recipient = models.ForeignKey(User, on_delete=models.PROTECT, related_name='inbox')
    subject = models.CharField(max_length=100)
    body = models.TextField(max_length=600)
    due = models.DateTimeField(default=timezone.now)
    read_at = models.DateTimeField(null=True)
    task_reminder = models.OneToOneField('NursingTask', null=True, on_delete=models.CASCADE, related_name='+')
    reminder_for = models.OneToOneField(Appointment, null=True, on_delete=models.CASCADE)

    class Meta:
        indexes = [models.Index(fields=['recipient', 'due'])]


class MedicineLot(Entry):
    medicine = models.CharField(max_length=100)
    batch = models.CharField(max_length=50)
    expiry = models.DateField()
    quantity = models.PositiveIntegerField()
    reorder_at = models.PositiveIntegerField(default=10)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['medicine', 'batch'], name='ops_medicine_lot')]

    def __str__(self):
        return f'{self.medicine} / {self.batch} ({self.quantity} left)'


class StockMovement(Entry):
    lot = models.ForeignKey(MedicineLot, on_delete=models.PROTECT)
    delta = models.IntegerField()
    item = models.OneToOneField(PrescriptionItem, null=True, on_delete=models.PROTECT)
    reason = models.CharField(max_length=150)


class LabOrder(Entry):
    patient = models.ForeignKey(Patient, on_delete=models.PROTECT)
    doctor = models.ForeignKey(Doctor, on_delete=models.PROTECT)
    service = models.CharField('Requested test', max_length=120)
    reference = models.CharField('Report reference', blank=True, max_length=100)
    status = models.CharField(max_length=16, default='requested', db_index=True)


class BloodUnit(Entry):
    code = models.CharField('Unit ID', max_length=60, unique=True)
    group = models.CharField('Blood group', max_length=3, choices=[(g, g) for g in
        ('A+', 'A-', 'B+', 'B-', 'O+', 'O-', 'AB+', 'AB-')])
    component = models.CharField(max_length=30, choices=[(x, x) for x in
        ('Whole blood', 'Red cells', 'Plasma', 'Platelets')])
    expiry = models.DateField()
    patient = models.ForeignKey(Patient, null=True, blank=True, on_delete=models.PROTECT)
    status = models.CharField(max_length=16, default='available', db_index=True)


class EmergencyCase(Entry):
    patient = models.ForeignKey(Patient, null=True, blank=True, on_delete=models.PROTECT)
    identifier = models.CharField('Temporary identifier', max_length=80, blank=True)
    doctor = models.ForeignKey(Doctor, on_delete=models.PROTECT)
    priority = models.CharField('Assigned priority', max_length=12, choices=[
        ('1', 'Critical'), ('2', 'Urgent'), ('3', 'Standard')])
    notes = models.TextField('Intake notes', max_length=500)
    outcome = models.CharField(max_length=160, blank=True)
    status = models.CharField(max_length=16, default='arrived', db_index=True)


class NursingTask(Entry):
    patient = models.ForeignKey(Patient, on_delete=models.PROTECT)
    assignee = models.ForeignKey(User, on_delete=models.PROTECT, related_name='nursing_tasks')
    task = models.CharField(max_length=200)
    due = models.DateTimeField()
    handover = models.CharField('Completion note', max_length=250, blank=True)
    status = models.CharField(max_length=16, default='assigned', db_index=True)


class Vehicle(Entry):
    registration = models.CharField('Registration number', max_length=32, unique=True)
    crew = models.CharField('Crew / driver', max_length=80)
    contact = models.CharField('Crew phone', max_length=22)
    status = models.CharField(max_length=16, default='available')

    def __str__(self):
        return f'{self.registration} - {self.crew}'


class Trip(Entry):
    vehicle = models.ForeignKey(Vehicle, on_delete=models.PROTECT, related_name='trips')
    patient = models.ForeignKey(Patient, null=True, blank=True, on_delete=models.PROTECT)
    pickup = models.CharField(max_length=180)
    destination = models.CharField(max_length=180)
    status = models.CharField(max_length=16, default='dispatched')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['vehicle'],
            condition=Q(status__in=['dispatched', 'transporting']), name='ops_one_active_trip')]
