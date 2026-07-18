from django.db import models

from apps.doctors.models import Doctor
from apps.patients.models import Patient
from apps.records.models import MedicalRecord


class Prescription(models.Model):
    id = models.AutoField(primary_key=True)
    record = models.ForeignKey(MedicalRecord, db_column='record_id', on_delete=models.DO_NOTHING)
    patient = models.ForeignKey(Patient, db_column='patient_id', on_delete=models.DO_NOTHING)
    doctor = models.ForeignKey(Doctor, db_column='doctor_id', on_delete=models.DO_NOTHING)
    issued_date = models.DateField()
    notes = models.TextField(blank=True)

    class Meta:
        db_table = 'prescriptions'
        managed = False

    def __str__(self):
        return f"Prescription {self.id}"


class PrescriptionItem(models.Model):
    id = models.AutoField(primary_key=True)
    prescription = models.ForeignKey(Prescription, db_column='prescription_id', on_delete=models.DO_NOTHING)
    medicine_name = models.CharField(max_length=100)
    dosage = models.CharField(max_length=50)
    frequency = models.CharField(max_length=50)
    duration_days = models.IntegerField()
    instructions = models.TextField(blank=True)

    class Meta:
        db_table = 'prescription_items'
        managed = False

    def __str__(self):
        return f"{self.medicine_name}"
