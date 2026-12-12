from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from apps.common.errors import Conflict
from apps.common.services import save_validated
from apps.common.observers import publish_change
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
    def plan(data, actor=None):
        vehicle = Vehicle.objects.select_for_update().get(pk=data['vehicle'].pk)
        if vehicle.archived_at:
            raise Conflict('Автомобіль архівний.')
        obj = save_validated(MaintenancePlan(**data))
        publish_change('maintenance.planned', obj, actor, status=obj.status)
        return obj

    @staticmethod
    @transaction.atomic
    def update(pk, data, actor=None):
        obj = lock_plan(pk)
        if 'vehicle' in data:
            raise Conflict('Автомобіль плану ТО не змінюється; створіть новий план.')
        if obj.status != 'PLANNED':
            raise Conflict('Редагувати можна лише заплановане ТО.')
        for key, value in data.items():
            setattr(obj, key, value)
        save_validated(obj)
        publish_change('maintenance.updated', obj, actor, status=obj.status)
        return obj

    @staticmethod
    @transaction.atomic
    def start(pk, actor=None):
        obj = lock_plan(pk)
        if obj.status != 'PLANNED' or obj.vehicle.archived_at:
            raise Conflict('ТО недоступне для початку.')
        if obj.vehicle.trips.filter(status='IN_PROGRESS').exists() or obj.vehicle.maintenance_plans.filter(status='IN_PROGRESS').exists():
            raise Conflict('Автомобіль уже в рейсі або на ТО.')
        obj.status, obj.started_at = 'IN_PROGRESS', timezone.now()
        obj.vehicle.technical_condition = Vehicle.Condition.IN_MAINTENANCE
        obj.vehicle.save()
        save_validated(obj)
        publish_change('maintenance.started', obj, actor, from_status='PLANNED', to_status=obj.status)
        return obj

    @staticmethod
    @transaction.atomic
    def complete(pk, data, actor):
        obj = lock_plan(pk)
        if obj.status != 'IN_PROGRESS':
            raise Conflict('Завершити можна лише поточне ТО.')
        now = timezone.now()
        record = save_validated(MaintenanceRecord(plan=obj, performed_at=now,
            odometer_km=obj.vehicle.odometer_km, work_description=data['work_description'],
            result_condition=data['result_condition'], created_by=actor))
        if data.get('amount') is not None:
            ExpenseService.record({'vehicle': obj.vehicle, 'category': 'REPAIR', 'amount': data['amount'],
                'incurred_on': timezone.localdate(now), 'maintenance_record': record, 'description': obj.title}, actor)
        obj.status, obj.completed_at = 'COMPLETED', now
        obj.save()
        obj.vehicle.technical_condition = record.result_condition
        obj.vehicle.save()
        if obj.repeat_days or obj.repeat_km:
            save_validated(MaintenancePlan(vehicle=obj.vehicle, title=obj.title,
                due_date=timezone.localdate(now)+timedelta(days=obj.repeat_days) if obj.repeat_days else None,
                due_odometer_km=obj.vehicle.odometer_km+obj.repeat_km if obj.repeat_km else None,
                repeat_days=obj.repeat_days, repeat_km=obj.repeat_km))
        publish_change('maintenance.completed', obj, actor, from_status='IN_PROGRESS', to_status=obj.status,
                       record_id=record.pk, odometer_km=record.odometer_km)
        return obj

    @staticmethod
    @transaction.atomic
    def cancel(pk, actor=None):
        obj = lock_plan(pk)
        if obj.status != 'PLANNED':
            raise Conflict('Скасувати можна лише заплановане ТО.')
        obj.status = 'CANCELLED'
        obj.save()
        publish_change('maintenance.cancelled', obj, actor, from_status='PLANNED', to_status=obj.status)
        return obj
