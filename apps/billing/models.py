from django.db import models

from apps.appointments.models import Appointment
from apps.patients.models import Patient


class Invoice(models.Model):
    id = models.AutoField(primary_key=True)
    patient = models.ForeignKey(Patient, db_column='patient_id', on_delete=models.DO_NOTHING)
    appointment = models.ForeignKey(
        Appointment,
        db_column='appointment_id',
        on_delete=models.DO_NOTHING,
        null=True,
        blank=True,
    )
    total_amount = models.IntegerField()
    status = models.CharField(max_length=20)
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'invoices'
        managed = False

    def __str__(self):
        return f"Invoice {self.id}"


class Payment(models.Model):
    id = models.AutoField(primary_key=True)
    invoice = models.ForeignKey(Invoice, db_column='invoice_id', on_delete=models.DO_NOTHING)
    amount = models.IntegerField()
    method = models.CharField(max_length=20)
    paid_at = models.DateTimeField()
    reference_no = models.CharField(max_length=50)

    class Meta:
        db_table = 'payments'
        managed = False

    def __str__(self):
        return f"Payment {self.id}"
