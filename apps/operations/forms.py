from django import forms
from django.utils import timezone

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.doctors.models import Doctor
from apps.patients.models import Patient
from apps.prescriptions.models import PrescriptionItem
from .models import BloodUnit, EmergencyCase, LabOrder, MedicineLot, NursingTask, Trip, Vehicle


def datetime_input():
    return forms.DateTimeInput(format='%Y-%m-%dT%H:%M', attrs={'type': 'datetime-local'})


class CheckIn(forms.Form):
    appointment = forms.ModelChoiceField(Appointment.objects.none(), required=False, label='Confirmed visit today',
                                         empty_label='Walk-in without appointment')
    patient = forms.ModelChoiceField(Patient.objects.none(), required=False, label='Walk-in patient')
    doctor = forms.ModelChoiceField(Doctor.objects.none(), required=False, label='Walk-in doctor')

    def clean(self):
        data = super().clean()
        if not data.get('appointment') and not (data.get('patient') and data.get('doctor')):
            raise forms.ValidationError('Select an appointment or both walk-in fields.')
        if data.get('appointment') and (data.get('patient') or data.get('doctor')):
            raise forms.ValidationError('Leave walk-in fields blank for a booked visit.')
        return data


class Message(forms.Form):
    recipient = forms.ModelChoiceField(User.objects.filter(is_active=True).order_by('username'))
    subject = forms.CharField(max_length=100)
    body = forms.CharField(max_length=600, widget=forms.Textarea(attrs={'rows': 3}))
    due = forms.DateTimeField(required=False, widget=datetime_input(), label='Deliver at (blank for now)')


class ExpiryForm(forms.ModelForm):
    def clean_expiry(self):
        expiry = self.cleaned_data['expiry']
        if expiry < timezone.localdate():
            raise forms.ValidationError('Expiry cannot be in the past.')
        return expiry


class StockForm(ExpiryForm):
    class Meta:
        model = MedicineLot
        fields = ['medicine', 'batch', 'expiry', 'quantity', 'reorder_at']
        widgets = {'expiry': forms.DateInput(attrs={'type': 'date'})}

    def clean_batch(self):
        return self.cleaned_data['batch'].upper()

    def clean_quantity(self):
        if self.cleaned_data['quantity'] <= 0:
            raise forms.ValidationError('Enter a positive quantity.')
        return self.cleaned_data['quantity']


class StockChange(forms.Form):
    lot = forms.ModelChoiceField(MedicineLot.objects.order_by('medicine', 'expiry'))
    direction = forms.ChoiceField(choices=[('receive', 'Receive stock'), ('issue', 'Dispense prescription'),
                                           ('remove', 'Remove damaged or expired stock')])
    quantity = forms.IntegerField(min_value=1, max_value=1000000)
    item = forms.ModelChoiceField(PrescriptionItem.objects.none(), required=False, label='Prescription item for dispensing')
    reason = forms.CharField(max_length=150, label='Reference or reason')

    def clean(self):
        data = super().clean()
        if bool(data.get('item')) != (data.get('direction') == 'issue'):
            raise forms.ValidationError('Select a prescription item only when dispensing.')
        return data


class LabForm(forms.ModelForm):
    class Meta:
        model = LabOrder
        fields = ['patient', 'doctor', 'service']


class UnitForm(ExpiryForm):
    class Meta:
        model = BloodUnit
        fields = ['code', 'group', 'component', 'expiry']
        widgets = {'expiry': forms.DateInput(attrs={'type': 'date'})}

    def clean_code(self):
        return self.cleaned_data['code'].upper()


class EmergencyForm(forms.ModelForm):
    class Meta:
        model = EmergencyCase
        fields = ['patient', 'identifier', 'doctor', 'priority', 'notes']
        widgets = {'notes': forms.Textarea(attrs={'rows': 3})}

    def clean(self):
        data = super().clean()
        if not data.get('patient') and not data.get('identifier'):
            raise forms.ValidationError('Choose a patient or enter a temporary identifier.')
        return data


class TaskForm(forms.ModelForm):
    class Meta:
        model = NursingTask
        fields = ['patient', 'assignee', 'task', 'due']
        widgets = {'due': datetime_input()}


class VehicleForm(forms.ModelForm):
    class Meta:
        model = Vehicle
        fields = ['registration', 'crew', 'contact']

    def clean_registration(self):
        return self.cleaned_data['registration'].upper()


class DispatchForm(forms.ModelForm):
    class Meta:
        model = Trip
        fields = ['vehicle', 'patient', 'pickup', 'destination']


def prepare(cls, user, data=None):
    form = cls(data, auto_id='id_' + cls.__name__ + '_%s')
    fields = form.fields
    if 'patient' in fields:
        patients = Patient.objects.filter(user__is_active=True).select_related('user')
        if user.role == 'doctor':
            patients = patients.filter(appointment__doctor__user=user).distinct()
        fields['patient'].queryset = patients.order_by('user__username')
        fields['patient'].label_from_instance = lambda p: f'#{p.pk} - {p.user.username}'
    if 'doctor' in fields:
        doctors = Doctor.objects.filter(user__is_active=True, is_listed=True).select_related('user')
        if user.role == 'doctor':
            doctors = doctors.filter(user=user)
            fields['doctor'].initial = doctors.first()
        fields['doctor'].queryset = doctors.order_by('user__username')
        fields['doctor'].label_from_instance = lambda d: d.user.username
    if 'appointment' in fields:
        fields['appointment'].queryset = Appointment.objects.filter(
            scheduled_at__date=timezone.localdate(), status='confirmed', ticket__isnull=True,
            patient__user__is_active=True, doctor__user__is_active=True, doctor__is_listed=True,
        ).select_related('patient__user', 'doctor__user').order_by('scheduled_at')
        fields['appointment'].label_from_instance = lambda a: (
            f'#{a.pk} {timezone.localtime(a.scheduled_at):%H:%M} - {a.patient} / {a.doctor.user.username}')
    if 'assignee' in fields:
        fields['assignee'].queryset = User.objects.filter(role__in=['staff', 'admin'], is_active=True)
    if 'vehicle' in fields:
        fields['vehicle'].queryset = Vehicle.objects.filter(status='available')
    if 'item' in fields:
        fields['item'].queryset = PrescriptionItem.objects.filter(
            stockmovement__isnull=True).select_related('prescription__patient__user').order_by('-pk')
        fields['item'].label_from_instance = lambda i: (
            f'Rx #{i.prescription_id} - {i.prescription.patient} / {i.medicine_name}')
    return form

