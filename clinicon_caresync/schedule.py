"""Clinic-local availability used by calendar, booking forms and API."""
from datetime import datetime, timedelta
import re

from django.core.exceptions import ValidationError
from django.utils import timezone


DAYS = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')
DAY_NAMES = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')
FORMAT_ERROR = 'Enter opening days and hours, for example Mon-Sat 09:00-17:00.'


def parse_doctor_availability(text):
    match = re.fullmatch(r'(.+?)\s+(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})', (text or '').strip())
    if not match:
        raise ValidationError(FORMAT_ERROR)
    labels, start, end = match.groups()
    try:
        opening = datetime.strptime(start, '%H:%M').time()
        closing = datetime.strptime(end, '%H:%M').time()
        days = set()
        for part in labels.lower().replace('.', '').split(','):
            names = [name.strip() for name in part.split('-')]
            if len(names) > 2 or any(name not in DAYS + DAY_NAMES for name in names):
                raise ValueError
            first, last = DAYS.index(names[0][:3]), DAYS.index(names[-1][:3])
            days.update((first + n) % 7 for n in range((last - first) % 7 + 1))
    except ValueError as exc:
        raise ValidationError(FORMAT_ERROR) from exc
    if closing <= opening:
        raise ValidationError('Closing time must be after opening time on the same day.')
    return days, opening, closing


def daily_slots(schedule, date, minutes):
    days, opening, closing = schedule
    if date.weekday() not in days:
        return
    current = timezone.make_aware(datetime.combine(date, opening))
    end = timezone.make_aware(datetime.combine(date, closing))
    step = timedelta(minutes=max(5, minutes))
    while current + step <= end:
        yield current
        current += step


def validate_visit(doctor, scheduled_at, minutes, lead):
    if not doctor.user.is_active or not doctor.is_listed:
        raise ValidationError('This doctor is no longer accepting appointments.')
    if scheduled_at <= timezone.now() + timedelta(minutes=lead):
        raise ValidationError(f'Please choose a time more than {lead} minutes from now.')
    try:
        schedule = parse_doctor_availability(doctor.availability)
    except ValidationError:
        raise ValidationError("Please contact the clinic to confirm this doctor's hours.")
    if scheduled_at not in daily_slots(schedule, timezone.localdate(scheduled_at), minutes):
        raise ValidationError("Please choose a listed time within the doctor's working hours.")
