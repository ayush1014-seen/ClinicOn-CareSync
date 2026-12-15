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
        managed = True

    @classmethod
    def with_occupancy(cls):
        active = Admission.objects.filter(
            room_id=models.OuterRef('pk'), status='admitted', discharged_at__isnull=True,
        )
        # Never advertise a bed with an unresolved admission discrepancy as free.
        return cls.objects.annotate(
            has_admission=models.Exists(active),
        ).annotate(
            operational_status=models.Case(
                models.When(has_admission=True, then=models.Value('occupied')),
                models.When(status='occupied', then=models.Value('unavailable')),
                default=models.F('status'),
                output_field=models.CharField(),
            )
        )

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
        managed = True

    def __str__(self):
        return f"Admission {self.id}"
