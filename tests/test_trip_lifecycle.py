from datetime import timedelta
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.db import transaction
from django.test import TestCase, override_settings

from apps.common.errors import Conflict
from apps.trips.models import Trip
from apps.trips.services import TripService
from tests.test_application import Fixtures


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class TripLifecycleTests(Fixtures, TestCase):
    def trip_in_state(self, status):
        trip = self.planned()
        if status in ('IN_PROGRESS', 'COMPLETED'):
            TripService.start(trip.pk, self.now - timedelta(hours=1))
        if status == 'COMPLETED':
            TripService.complete(trip.pk, 10120, self.now)
        if status == 'CANCELLED':
            TripService.cancel(trip.pk, 'Зміна маршруту')
        return Trip.objects.get(pk=trip.pk)

    def action(self, trip, action):
        if action == 'replan':
            return TripService.replan(trip.pk, {'route_destination': 'Дрогобич'})
        if action == 'start':
            return TripService.start(trip.pk, self.now - timedelta(minutes=30))
        if action == 'complete':
            return TripService.complete(trip.pk, 10120, self.now)
        return TripService.cancel(trip.pk, 'Зміна маршруту')

    def test_all_state_action_combinations(self):
        allowed = {
            'PLANNED': {'replan': 'PLANNED', 'start': 'IN_PROGRESS', 'cancel': 'CANCELLED'},
            'IN_PROGRESS': {'complete': 'COMPLETED'},
            'COMPLETED': {},
            'CANCELLED': {},
        }
        for status, actions in allowed.items():
            for action in ('replan', 'start', 'complete', 'cancel'):
                with self.subTest(status=status, action=action), transaction.atomic():
                    trip = self.trip_in_state(status)
                    before = Trip.objects.values().get(pk=trip.pk)
                    self.vehicle.refresh_from_db()
                    odometer = self.vehicle.odometer_km
                    if action in actions:
                        self.assertEqual(self.action(trip, action).status, actions[action])
                    else:
                        with self.assertRaises(Conflict):
                            self.action(trip, action)
                        self.assertEqual(Trip.objects.values().get(pk=trip.pk), before)
                        self.vehicle.refresh_from_db()
                        self.assertEqual(self.vehicle.odometer_km, odometer)
                    transaction.set_rollback(True)

    def test_reassignment_checks_and_updates_both_resources(self):
        trip = self.planned()
        updated = TripService.replan(trip.pk, {'vehicle': self.vehicle2, 'driver': self.driver2})
        self.assertEqual((updated.vehicle_id, updated.driver_id), (self.vehicle2.pk, self.driver2.pk))
        self.assertEqual(self.planned().status, 'PLANNED')

    def test_reassignment_conflict_rolls_back_original_resources(self):
        trip = self.planned()
        self.planned(self.vehicle2, self.driver2)
        with self.assertRaises(Conflict):
            TripService.replan(trip.pk, {'vehicle': self.vehicle2, 'driver': self.driver2})
        trip.refresh_from_db()
        self.assertEqual((trip.vehicle_id, trip.driver_id), (self.vehicle.pk, self.driver.pk))

    def test_failed_vehicle_write_rolls_back_trip_completion(self):
        trip = self.trip_in_state('IN_PROGRESS')
        with patch('apps.fleet.models.Vehicle.save', side_effect=RuntimeError('write failed')):
            with self.assertRaises(RuntimeError):
                TripService.complete(trip.pk, 10120, self.now)
        trip.refresh_from_db()
        self.vehicle.refresh_from_db()
        self.assertEqual(trip.status, 'IN_PROGRESS')
        self.assertIsNone(trip.end_odometer_km)
        self.assertEqual(self.vehicle.odometer_km, 10000)

    def test_bad_completion_time_preserves_active_trip(self):
        trip = self.trip_in_state('IN_PROGRESS')
        for at in (trip.actual_start_at, self.now + timedelta(hours=1)):
            with self.subTest(at=at), self.assertRaises(ValidationError):
                TripService.complete(trip.pk, 10120, at)
        trip.refresh_from_db()
        self.assertEqual(trip.status, 'IN_PROGRESS')

    def test_bad_plan_and_replan_intervals_are_rejected(self):
        with self.assertRaises(ValidationError):
            self.planned(start=self.now, end=self.now - timedelta(hours=1))
        self.assertFalse(Trip.objects.exists())
        trip = self.planned()
        before = trip.planned_end_at
        with self.assertRaises(ValidationError):
            TripService.replan(trip.pk, {'planned_end_at': trip.planned_start_at})
        trip.refresh_from_db()
        self.assertEqual(trip.planned_end_at, before)

    def test_start_before_previous_return_is_rejected(self):
        self.completed(self.now - timedelta(hours=4), self.now - timedelta(hours=1))
        trip = self.planned()
        with self.assertRaises(Conflict):
            TripService.start(trip.pk, self.now - timedelta(minutes=90))
        trip.refresh_from_db()
        self.assertEqual(trip.status, 'PLANNED')

    def test_changed_assignment_during_locking_is_rejected(self):
        trip = self.planned()
        stale_snapshot = Trip.objects.get(pk=trip.pk)
        TripService.replan(trip.pk, {'vehicle': self.vehicle2, 'driver': self.driver2})
        with patch.object(Trip.objects, 'get', return_value=stale_snapshot):
            with self.assertRaises(Conflict):
                TripService.start(trip.pk)
        trip.refresh_from_db()
        self.assertEqual(trip.status, 'PLANNED')
        self.assertEqual((trip.vehicle_id, trip.driver_id), (self.vehicle2.pk, self.driver2.pk))

    def test_blank_cancellation_reason_preserves_reservation(self):
        trip = self.planned()
        with self.assertRaises(ValidationError):
            TripService.cancel(trip.pk, '  ')
        trip.refresh_from_db()
        self.assertEqual(trip.status, 'PLANNED')
        with self.assertRaises(Conflict):
            self.planned()

    def test_api_lifecycle_keeps_response_contract(self):
        trip = self.planned()
        response = self.client.post(f'/api/v1/trips/{trip.pk}/start/', {}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['status'], 'IN_PROGRESS')
        self.assertIn('warnings', response.data)
        response = self.client.post(f'/api/v1/trips/{trip.pk}/complete/',
                                    {'end_odometer_km': 10120}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['distance_km'], 120)
        self.assertEqual(self.client.post(f'/api/v1/trips/{trip.pk}/complete/',
                                         {'end_odometer_km': 10240}, format='json').status_code, 409)

    def test_rejected_api_actions_keep_conflict_message(self):
        trip = self.trip_in_state('COMPLETED')
        for action, data in [('start', {}), ('complete', {'end_odometer_km': 10240}),
                             ('cancel', {'cancellation_reason': 'Причина'})]:
            with self.subTest(action=action):
                response = self.client.post(f'/api/v1/trips/{trip.pk}/{action}/', data, format='json')
                self.assertEqual(response.status_code, 409)
                self.assertEqual(response.data['code'], 'resource_conflict')
                self.assertTrue(response.data['message'])
