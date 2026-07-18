from django.db import models

from apps.doctors.models import Doctor
from apps.patients.models import Patient


class Room(models.Model):
    id = models.AutoField(primary_key=True)
    room_number = models.CharField(max_length=10, unique=True)
    room_type = models.CharField(max_length=30)
    status = models.CharField(max_length=20)
    daily_rate = models.IntegerField()

    class Meta:
        db_table = 'rooms'
        managed = False

    def __str__(self):
        return self.room_number


class Admission(models.Model):
    id = models.AutoField(primary_key=True)
    patient = models.ForeignKey(Patient, db_column='patient_id', on_delete=models.DO_NOTHING)
    doctor = models.ForeignKey(Doctor, db_column='doctor_id', on_delete=models.DO_NOTHING)
    room = models.ForeignKey(Room, db_column='room_id', on_delete=models.DO_NOTHING)
    admitted_at = models.DateTimeField()
    discharged_at = models.DateTimeField(null=True, blank=True)
    reason = models.TextField(blank=True)
    status = models.CharField(max_length=20)

    class Meta:
        db_table = 'admissions'
        managed = False

    def __str__(self):
        return f"Admission {self.id}"
