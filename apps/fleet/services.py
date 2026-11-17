from django.db import transaction
from django.utils import timezone
from apps.common.errors import Conflict
from apps.common.services import save_validated, refresh_reminders
from .models import Vehicle


class VehicleService:
    @staticmethod
    @transaction.atomic
    def create(data):
        return save_validated(Vehicle(**data))

    @staticmethod
    @transaction.atomic
    def update(pk, data):
        obj = Vehicle.objects.select_for_update().get(pk=pk)
        if obj.archived_at:
            raise Conflict('Архівний автомобіль не редагується.')
        if data.get('technical_condition') == Vehicle.Condition.IN_MAINTENANCE:
            raise Conflict('Стан «На ТО» встановлюється початком техобслуговування.')
        if obj.technical_condition == Vehicle.Condition.IN_MAINTENANCE:
            raise Conflict('Спочатку завершіть поточне ТО.')
        if obj.trips.filter(status='IN_PROGRESS').exists() and 'technical_condition' in data:
            raise Conflict('Техстан не змінюється під час рейсу.')
        for key, value in data.items():
            setattr(obj, key, value)
        save_validated(obj)
        refresh_reminders()
        return obj

    @staticmethod
    @transaction.atomic
    def archive(pk):
        obj = Vehicle.objects.select_for_update().get(pk=pk)
        if obj.trips.filter(status__in=['PLANNED', 'IN_PROGRESS']).exists() or obj.maintenance_plans.filter(status='IN_PROGRESS').exists():
            raise Conflict('Спочатку перенесіть або скасуйте рейси та завершіть ТО.')
        if obj.archived_at is None:
            obj.archived_at = timezone.now()
            obj.save()
        refresh_reminders()
        return obj
