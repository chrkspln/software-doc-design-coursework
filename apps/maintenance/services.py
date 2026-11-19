from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from apps.common.errors import Conflict
from apps.common.services import save_validated, refresh_reminders
from apps.expenses.services import ExpenseService
from apps.fleet.models import Vehicle
from .models import MaintenancePlan, MaintenanceRecord


def lock_plan(pk):
    original = MaintenancePlan.objects.get(pk=pk)
    vehicle = Vehicle.objects.select_for_update().get(pk=original.vehicle_id)
    plan = MaintenancePlan.objects.select_for_update().get(pk=pk)
    plan.vehicle = vehicle
    return plan


class MaintenanceService:
    @staticmethod
    @transaction.atomic
    def plan(data):
        vehicle = Vehicle.objects.select_for_update().get(pk=data['vehicle'].pk)
        if vehicle.archived_at:
            raise Conflict('Автомобіль архівний.')
        obj = save_validated(MaintenancePlan(**data))
        refresh_reminders()
        return obj

    @staticmethod
    @transaction.atomic
    def update(pk, data):
        obj = lock_plan(pk)
        if 'vehicle' in data:
            raise Conflict('Автомобіль плану ТО не змінюється; створіть новий план.')
        if obj.status != 'PLANNED':
            raise Conflict('Редагувати можна лише заплановане ТО.')
        for key, value in data.items():
            setattr(obj, key, value)
        save_validated(obj)
        refresh_reminders()
        return obj

    @staticmethod
    @transaction.atomic
    def start(pk):
        obj = lock_plan(pk)
        if obj.status != 'PLANNED' or obj.vehicle.archived_at:
            raise Conflict('ТО недоступне для початку.')
        if obj.vehicle.trips.filter(status='IN_PROGRESS').exists() or obj.vehicle.maintenance_plans.filter(status='IN_PROGRESS').exists():
            raise Conflict('Автомобіль уже в рейсі або на ТО.')
        obj.status, obj.started_at = 'IN_PROGRESS', timezone.now()
        obj.vehicle.technical_condition = Vehicle.Condition.IN_MAINTENANCE
        obj.vehicle.save()
        save_validated(obj)
        refresh_reminders()
        return obj
