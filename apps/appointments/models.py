from django.db import models

from apps.doctors.models import Doctor
from apps.patients.models import Patient


class Appointment(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('confirmed', 'Confirmed'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ]

    id = models.AutoField(primary_key=True)
    patient = models.ForeignKey(Patient, db_column='patient_id', on_delete=models.DO_NOTHING)
    doctor = models.ForeignKey(Doctor, db_column='doctor_id', on_delete=models.DO_NOTHING)
    scheduled_at = models.DateTimeField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES)
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'appointments'
        managed = False

    def __str__(self):
        return f"{self.patient.user.username} with {self.doctor.user.username}"
