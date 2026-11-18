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


def preflight(trip, at=None):
    at = at or timezone.now()
    today = timezone.localdate(at)
    vehicle, driver = trip.vehicle, trip.driver
    blockers, warnings = [], []
    if vehicle.archived_at or not driver.is_active:
        blockers.append('Автомобіль або водій неактивний.')
    if vehicle.technical_condition != Vehicle.Condition.SERVICEABLE:
        blockers.append('Автомобіль несправний або перебуває на ТО.')
    if not driver.license_number or not driver.license_valid_until:
        blockers.append('Посвідчення водія відсутнє або дані неповні.')
    elif driver.license_valid_until < today:
        blockers.append('Строк посвідчення водія закінчився.')
    if driver.license_issued_on and driver.license_issued_on > today:
        blockers.append('Посвідчення ще не набуло чинності.')
    if vehicle.required_license_category not in driver.license_categories:
        blockers.append('Немає потрібної категорії посвідчення.')
    if driver.license_valid_until and driver.license_valid_until < timezone.localdate(trip.planned_end_at):
        warnings.append('Посвідчення закінчується до планового повернення.')
    active = Trip.objects.filter(status='IN_PROGRESS').filter(Q(vehicle=vehicle) | Q(driver=driver)).exclude(pk=trip.pk)
    if active.exists():
        blockers.append('Автомобіль або водій уже перебуває в рейсі.')
    if not vehicle.insurance_policies.filter(valid_from__lte=today, valid_until__gte=today).exists():
        warnings.append('Немає чинного страхового полісу.')
    exam = driver.medical_exams.filter(examined_on__lte=today).first()
    if not exam or exam.valid_until < today or exam.result != 'FIT':
        warnings.append('Медогляд відсутній, прострочений або має негативний результат.')
    inspection = vehicle.technical_inspections.filter(inspected_on__lte=today).first()
    if not inspection or inspection.valid_until < today or inspection.result != 'PASSED':
        warnings.append('Технічна перевірка відсутня, прострочена або не пройдена.')
    if vehicle.maintenance_plans.filter(status='PLANNED').filter(Q(due_date__lte=today) | Q(due_odometer_km__lte=vehicle.odometer_km)).exists():
        warnings.append('Настав або минув строк планового ТО.')
    return {'blockers': blockers, 'warnings': warnings}


def locked_trip(pk, new_vehicle=None, new_driver=None):
    snapshot = Trip.objects.get(pk=pk)
    vehicles = sorted({snapshot.vehicle_id, new_vehicle.pk if new_vehicle else snapshot.vehicle_id})
    drivers = sorted({snapshot.driver_id, new_driver.pk if new_driver else snapshot.driver_id})
    locked_vehicles = {v.pk: v for v in Vehicle.objects.select_for_update().filter(pk__in=vehicles).order_by('pk')}
    locked_drivers = {v.pk: v for v in Driver.objects.select_for_update().filter(pk__in=drivers).order_by('pk')}
    trip = Trip.objects.select_for_update().get(pk=pk)
    if trip.vehicle_id != snapshot.vehicle_id or trip.driver_id != snapshot.driver_id:
        raise Conflict('Рейс змінився одночасно. Оновіть сторінку та повторіть дію.')
    trip.vehicle, trip.driver = locked_vehicles[trip.vehicle_id], locked_drivers[trip.driver_id]
    return trip, locked_vehicles, locked_drivers


class TripService:
    @staticmethod
    @transaction.atomic
    def plan(data, actor):
        vehicle = Vehicle.objects.select_for_update().get(pk=data['vehicle'].pk)
        driver = Driver.objects.select_for_update().get(pk=data['driver'].pk)
        if data['planned_start_at'] >= data['planned_end_at']:
            raise ValidationError({'planned_end_at': 'Повернення має бути пізніше виїзду.'})
        check_resources(vehicle, driver, data['planned_start_at'], data['planned_end_at'])
        trip = save_validated(Trip(**{**data, 'vehicle': vehicle, 'driver': driver}, created_by=actor))
        return trip

    @staticmethod
    @transaction.atomic
    def replan(pk, data):
        trip, vehicles, drivers = locked_trip(pk, data.get('vehicle'), data.get('driver'))
        if trip.status != 'PLANNED':
            raise Conflict('Редагувати можна лише запланований рейс.')
        for key, value in data.items():
            if key == 'vehicle': value = vehicles[value.pk]
            if key == 'driver': value = drivers[value.pk]
            setattr(trip, key, value)
        if trip.planned_start_at >= trip.planned_end_at:
            raise ValidationError({'planned_end_at': 'Повернення має бути пізніше виїзду.'})
        check_resources(trip.vehicle, trip.driver, trip.planned_start_at, trip.planned_end_at, trip.pk)
        return save_validated(trip)

    @staticmethod
    @transaction.atomic
    def start(pk, at=None):
        trip, _, _ = locked_trip(pk)
        if trip.status != 'PLANNED':
            raise Conflict('Почати можна лише запланований рейс.')
        now = timezone.now()
        at = at or now
        if at > now or at < trip.vehicle.activated_at:
            raise ValidationError({'actual_start_at': 'Час має бути в межах фактичного обліку автомобіля і не в майбутньому.'})
        result = preflight(trip, at)
        if result['blockers']:
            raise Conflict(' '.join(result['blockers']))
        previous_end = Trip.objects.filter(status='COMPLETED').filter(Q(vehicle=trip.vehicle) | Q(driver=trip.driver)).aggregate(value=Max('actual_end_at'))['value']
        if previous_end and at < previous_end:
            raise Conflict('Час виїзду перетинає попередній завершений рейс.')
        check_resources(trip.vehicle, trip.driver, at, max(trip.planned_end_at, now, at + timedelta(microseconds=1)), trip.pk)
        trip.actual_start_at = at
        trip.start_odometer_km = trip.vehicle.odometer_km
        trip.status = 'IN_PROGRESS'
        save_validated(trip)
        refresh_reminders()
        return trip

    @staticmethod
    @transaction.atomic
    def complete(pk, end_odometer_km, at=None):
        trip, _, _ = locked_trip(pk)
        if trip.status != 'IN_PROGRESS':
            raise Conflict('Завершити можна лише поточний рейс.')
        at = at or timezone.now()
        if at > timezone.now() or at <= trip.actual_start_at:
            raise ValidationError({'actual_end_at': 'Повернення має бути пізніше виїзду і не в майбутньому.'})
        if end_odometer_km < trip.start_odometer_km:
            raise ValidationError({'end_odometer_km': 'Одометр не може зменшуватися.'})
        trip.actual_end_at, trip.end_odometer_km, trip.status = at, end_odometer_km, 'COMPLETED'
        save_validated(trip)
        trip.vehicle.odometer_km = end_odometer_km
        trip.vehicle.save()
        refresh_reminders()
        return trip

    @staticmethod
    @transaction.atomic
    def cancel(pk, reason):
        trip, _, _ = locked_trip(pk)
        if trip.status != 'PLANNED':
            raise Conflict('Скасувати можна лише запланований рейс.')
        if not reason.strip():
            raise ValidationError({'cancellation_reason': 'Вкажіть причину скасування.'})
        trip.status, trip.cancellation_reason = 'CANCELLED', reason.strip()
        return save_validated(trip)
