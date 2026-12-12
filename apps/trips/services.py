from django.core.exceptions import ValidationError
from django.db import transaction
from apps.common.errors import Conflict
from apps.common.services import save_validated
from apps.common.observers import publish_change
from apps.drivers.models import Driver
from apps.fleet.models import Vehicle
from .checks import check_resources, preflight
from .models import Trip
from .states import TripLifecycle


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
        publish_change('trip.planned', trip, actor, status=trip.status)
        return trip

    @staticmethod
    @transaction.atomic
    def replan(pk, data, actor=None):
        trip, vehicles, drivers = locked_trip(pk, data.get('vehicle'), data.get('driver'))
        data = dict(data)
        if 'vehicle' in data:
            data['vehicle'] = vehicles[data['vehicle'].pk]
        if 'driver' in data:
            data['driver'] = drivers[data['driver'].pk]
        result = TripLifecycle(trip).replan(data)
        publish_change('trip.replanned', result, actor, status=result.status)
        return result

    @staticmethod
    @transaction.atomic
    def start(pk, at=None, actor=None):
        trip, _, _ = locked_trip(pk)
        result = TripLifecycle(trip).start(at)
        publish_change('trip.started', result, actor, from_status='PLANNED', to_status=result.status)
        return result

    @staticmethod
    @transaction.atomic
    def complete(pk, end_odometer_km, at=None, actor=None):
        trip, _, _ = locked_trip(pk)
        result = TripLifecycle(trip).complete(end_odometer_km, at)
        publish_change('trip.completed', result, actor, from_status='IN_PROGRESS',
                       to_status=result.status, end_odometer_km=result.end_odometer_km)
        return result

    @staticmethod
    @transaction.atomic
    def cancel(pk, reason, actor=None):
        trip, _, _ = locked_trip(pk)
        result = TripLifecycle(trip).cancel(reason)
        publish_change('trip.cancelled', result, actor, from_status='PLANNED', to_status=result.status)
        return result
