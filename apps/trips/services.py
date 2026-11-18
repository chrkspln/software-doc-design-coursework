from datetime import timedelta
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Max
from django.utils import timezone
from apps.common.errors import Conflict
from apps.common.services import save_validated, refresh_reminders
from apps.drivers.models import Driver
from apps.fleet.models import Vehicle
from .models import Trip


def check_resources(vehicle, driver, start, end, exclude=None):
    if vehicle.archived_at or not driver.is_active:
        raise Conflict('Автомобіль або водій неактивний.')
    conflicts = Trip.objects.filter(status__in=['PLANNED', 'IN_PROGRESS'], planned_start_at__lt=end, planned_end_at__gt=start).filter(Q(vehicle=vehicle) | Q(driver=driver))
    if exclude:
        conflicts = conflicts.exclude(pk=exclude)
    if conflicts.exists():
        raise Conflict('Автомобіль або водій уже зайнятий у вибраний час.')
