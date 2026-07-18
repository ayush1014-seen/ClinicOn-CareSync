from django.db import models


class User(models.Model):
    ROLE_CHOICES = [
        ('admin', 'Admin'),
        ('doctor', 'Doctor'),
        ('patient', 'Patient'),
        ('staff', 'Staff'),
    ]

    id = models.AutoField(primary_key=True)
    username = models.CharField(max_length=50, unique=True)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=20, blank=True)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    password_hash = models.CharField(max_length=128)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'users'
        managed = False

    @property
    def is_authenticated(self):
        return True

    @property
    def is_anonymous(self):
        return False

    def __str__(self):
        return f"{self.username} ({self.role})"


class LoginEvent(models.Model):
    EVENT_CHOICES = [
        ('login', 'Login'),
        ('logout', 'Logout'),
    ]

    id = models.AutoField(primary_key=True)
    user = models.ForeignKey(User, db_column='user_id', on_delete=models.DO_NOTHING)
    event_type = models.CharField(max_length=20, choices=EVENT_CHOICES)
    ip_address = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'login_events'
        managed = False

    def __str__(self):
        return f"{self.user.username} {self.event_type}"


class PasswordResetOTP(models.Model):
    id = models.AutoField(primary_key=True)
    user = models.ForeignKey(User, db_column='user_id', on_delete=models.DO_NOTHING)
    code_hash = models.CharField(max_length=128)
    attempts = models.IntegerField(default=0)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'password_reset_otps'
        managed = False


class DoctorRegistrationRequest(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
    ]

    id = models.AutoField(primary_key=True)
    full_name = models.CharField(max_length=80)
    email = models.EmailField()
    phone = models.CharField(max_length=20)
    department_id = models.IntegerField()
    specialization = models.CharField(max_length=100)
    license_no = models.CharField(max_length=50)
    years_experience = models.IntegerField()
    consultation_fee = models.IntegerField()
    availability = models.CharField(max_length=120)
    bio = models.TextField(blank=True)
    password_hash = models.CharField(max_length=128)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES)
    admin_notes = models.TextField(blank=True)
    created_at = models.DateTimeField()
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'doctor_registration_requests'
        managed = False

    def __str__(self):
        return f"{self.full_name} ({self.status})"


class SystemSetting(models.Model):
    id = models.AutoField(primary_key=True)
    setting_key = models.CharField(max_length=50, unique=True)
    setting_label = models.CharField(max_length=100)
    setting_value = models.TextField(blank=True)
    updated_at = models.DateTimeField()

    class Meta:
        db_table = 'system_settings'
        managed = False

    def __str__(self):
        return self.setting_label
