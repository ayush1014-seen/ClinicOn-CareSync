from django.conf import settings
from django.db import models

from apps.appointments.models import Appointment
from apps.doctors.models import Doctor
from apps.patients.models import Patient


class MedicalRecord(models.Model):
    id = models.AutoField(primary_key=True)
    patient = models.ForeignKey(Patient, db_column='patient_id', on_delete=models.DO_NOTHING)
    doctor = models.ForeignKey(Doctor, db_column='doctor_id', on_delete=models.DO_NOTHING)
    appointment = models.ForeignKey(
        Appointment,
        db_column='appointment_id',
        on_delete=models.DO_NOTHING,
        null=True,
        blank=True,
    )
    diagnosis = models.CharField(max_length=200)
    symptoms = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'medical_records'
        managed = False

    def __str__(self):
        return f"Record {self.id} for {self.patient.user.username}"


class RecordAttachment(models.Model):
    id = models.AutoField(primary_key=True)
    record = models.ForeignKey(MedicalRecord, db_column='record_id', on_delete=models.DO_NOTHING)
    file_name = models.CharField(max_length=255)
    file_path = models.CharField(max_length=255)
    uploaded_at = models.DateTimeField()

    class Meta:
        db_table = 'record_attachments'
        managed = False

    @property
    def public_url(self):
        return f"/records/attachments/{self.id}/download/"

    def __str__(self):
        return self.file_name
