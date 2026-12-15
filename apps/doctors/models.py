from django.db import models

from apps.accounts.models import User
from apps.departments.models import Department


class Doctor(models.Model):
    id = models.AutoField(primary_key=True)
    user = models.ForeignKey(User, db_column='user_id', on_delete=models.DO_NOTHING, related_name='doctor_profile')
    department = models.ForeignKey(Department, db_column='department_id', on_delete=models.DO_NOTHING)
    is_listed = models.BooleanField(default=True, db_default=True)
    license_no = models.CharField(max_length=50)
    specialization = models.CharField(max_length=100)
    years_experience = models.IntegerField()
    bio = models.TextField(blank=True)
    consultation_fee = models.IntegerField()
    availability = models.TextField(blank=True)

    class Meta:
        db_table = 'doctors'
        managed = True

    def __str__(self):
        return f"Dr. {self.user.username}"
