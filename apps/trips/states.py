from abc import ABC
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db.models import Q, Max
from django.utils import timezone

from apps.common.errors import Conflict
from apps.common.services import save_validated
from .checks import check_resources, preflight
from .models import Trip


class TripState(ABC):
    def replan(self, context, data):
        raise Conflict('Редагувати можна лише запланований рейс.')

    def start(self, context, at):
        raise Conflict('Почати можна лише запланований рейс.')

    def complete(self, context, end_odometer_km, at):
        raise Conflict('Завершити можна лише поточний рейс.')

    def cancel(self, context, reason):
        raise Conflict('Скасувати можна лише запланований рейс.')


class PlannedTripState(TripState):
    def replan(self, context, data):
        trip = context.trip
        for key, value in data.items():
            setattr(trip, key, value)
        if trip.planned_start_at >= trip.planned_end_at:
            raise ValidationError({'planned_end_at': 'Повернення має бути пізніше виїзду.'})
        check_resources(trip.vehicle, trip.driver, trip.planned_start_at, trip.planned_end_at, trip.pk)
        return save_validated(trip)

    def start(self, context, at):
        trip = context.trip
        now = timezone.now()
        at = at or now
        if at > now or at < trip.vehicle.activated_at:
            raise ValidationError({'actual_start_at': 'Час має бути в межах фактичного обліку автомобіля і не в майбутньому.'})
        result = preflight(trip, at)
        if result['blockers']:
            raise Conflict(' '.join(result['blockers']))
        previous_end = Trip.objects.filter(status='COMPLETED').filter(
            Q(vehicle=trip.vehicle) | Q(driver=trip.driver)).aggregate(value=Max('actual_end_at'))['value']
        if previous_end and at < previous_end:
            raise Conflict('Час виїзду перетинає попередній завершений рейс.')
        check_resources(trip.vehicle, trip.driver, at,
                        max(trip.planned_end_at, now, at + timedelta(microseconds=1)), trip.pk)
        trip.actual_start_at = at
        trip.start_odometer_km = trip.vehicle.odometer_km
        context.transition_to(Trip.Status.IN_PROGRESS)
        return save_validated(trip)

    def cancel(self, context, reason):
        if not reason.strip():
            raise ValidationError({'cancellation_reason': 'Вкажіть причину скасування.'})
        context.trip.cancellation_reason = reason.strip()
        context.transition_to(Trip.Status.CANCELLED)
        return save_validated(context.trip)


class InProgressTripState(TripState):
    def complete(self, context, end_odometer_km, at):
        trip = context.trip
        at = at or timezone.now()
        if at > timezone.now() or at <= trip.actual_start_at:
            raise ValidationError({'actual_end_at': 'Повернення має бути пізніше виїзду і не в майбутньому.'})
        if end_odometer_km < trip.start_odometer_km:
            raise ValidationError({'end_odometer_km': 'Одометр не може зменшуватися.'})
        trip.actual_end_at, trip.end_odometer_km = at, end_odometer_km
        context.transition_to(Trip.Status.COMPLETED)
        save_validated(trip)
        trip.vehicle.odometer_km = end_odometer_km
        trip.vehicle.save()
        return trip


class CompletedTripState(TripState):
    pass


class CancelledTripState(TripState):
    pass


class TripLifecycle:
    states = {
        Trip.Status.PLANNED: PlannedTripState,
        Trip.Status.IN_PROGRESS: InProgressTripState,
        Trip.Status.COMPLETED: CompletedTripState,
        Trip.Status.CANCELLED: CancelledTripState,
    }

    def __init__(self, trip):
        self.trip = trip
        self.state = self.states[trip.status]()

    def transition_to(self, status):
        self.state = self.states[status]()
        self.trip.status = status

    def replan(self, data):
        return self.state.replan(self, data)

    def start(self, at=None):
        return self.state.start(self, at)

    def complete(self, end_odometer_km, at=None):
        return self.state.complete(self, end_odometer_km, at)

    def cancel(self, reason):
        return self.state.cancel(self, reason)
