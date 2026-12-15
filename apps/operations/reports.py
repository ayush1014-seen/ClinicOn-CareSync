import csv
from datetime import timedelta

from django import forms
from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from django.http import HttpResponse
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.billing.models import Payment
from .models import EmergencyCase, LabOrder, NursingTask, StockMovement, Ticket, Trip


class Period(forms.Form):
    start = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    end = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))

    def clean(self):
        data = super().clean()
        if data.get('start') and data.get('end'):
            if not 0 <= (data['end'] - data['start']).days <= 365:
                raise forms.ValidationError('Choose a chronological range of up to 366 days.')
        return data


def report(request):
    today = timezone.localdate()
    initial = {'start': today - timedelta(days=29), 'end': today}
    period = Period(request.GET if 'start' in request.GET or 'end' in request.GET else None, initial=initial)
    if period.is_bound and not period.is_valid():
        return {'period': period}
    dates = period.cleaned_data if period.is_bound else initial
    start, end = dates['start'], dates['end']
    visits = Appointment.objects.filter(scheduled_at__date__range=(start, end))
    payments = Payment.objects.filter(paid_at__date__range=(start, end))
    activity = [
        ('Check-ins', Ticket.objects), ('Emergency arrivals', EmergencyCase.objects),
        ('Lab orders', LabOrder.objects), ('Nursing assignments', NursingTask.objects),
        ('Ambulance journeys', Trip.objects), ('Dispensings', StockMovement.objects.filter(item__isnull=False)),
    ]
    volumes = [(name, qs.filter(created_at__date__range=(start, end)).count()) for name, qs in activity]
    totals = visits.count()
    done = visits.filter(status='completed').count()
    cash = payments.aggregate(amount=Sum('amount'))['amount'] or 0
    department = 'doctor__department__name'
    departments = list(visits.values_list(department).annotate(total=Count('pk')).order_by('-total', department))
    status = list(visits.values_list('status').annotate(total=Count('pk')).order_by('-total'))
    daily = dict(visits.annotate(dt=TruncDate('scheduled_at')).values_list('dt').annotate(n=Count('pk')).order_by())
    money = dict(payments.annotate(dt=TruncDate('paid_at')).values_list('dt').annotate(n=Sum('amount')).order_by())
    days = [start + timedelta(days=i) for i in range((end-start).days+1)]
    peak = max(daily.values(), default=1)
    series = [(day, daily.get(day, 0), round(100*daily.get(day, 0)/peak), money.get(day, 0)) for day in days]
    if request.GET.get('export') == 'csv':
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="hospital-{start}-{end}.csv"'
        response['Cache-Control'] = 'private, no-store'
        writer = csv.writer(response)
        writer.writerow(['Date', 'Scheduled visits', 'Payments INR'])
        writer.writerows((day, count, amount) for day, count, _, amount in series)
        for label, rows in [('Service', volumes), ('Department', departments), ('Status', status)]:
            writer.writerow([])
            writer.writerow([label, 'Count'])
            for name, count in rows:
                safe = "'" + name if name.lstrip().startswith(('=', '+', '-', '@')) else name
                writer.writerow([safe, count])
        return response
    return dict(period=period, start=start, end=end, series=series, volumes=volumes, departments=departments,
                statuses=status, metrics=[('Visits scheduled', totals), ('Completed', done),
                ('Completion rate', f'{round(done*100/totals)}%' if totals else '-'), ('Collected (INR)', cash)])

