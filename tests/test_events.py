from datetime import timedelta
from unittest.mock import Mock, patch

from django.db import transaction
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings

from apps.audit.models import AuditEntry
from apps.common.errors import Conflict
from apps.common.events import DomainEvent, EventPublisher
from apps.common.observers import AuditLogObserver, publisher
from apps.maintenance.models import MaintenancePlan, MaintenanceRecord
from apps.maintenance.services import MaintenanceService
from apps.reminders.models import Reminder, Notification
from apps.trips.models import Trip
from apps.trips.services import TripService
from tests.test_application import Fixtures


class PublisherTests(SimpleTestCase):
    def test_observers_can_subscribe_once_and_unsubscribe(self):
        subject = EventPublisher()
        first, second = Mock(), Mock()
        event = DomainEvent('trip.completed', 'trips.trip', 1)
        subject.attach(first)
        subject.attach(first)
        subject.attach(second)
        subject.detach(first)
        subject.notify(event)
        first.update.assert_not_called()
        second.update.assert_called_once_with(event)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ObserverTests(Fixtures, TestCase):
    def test_trip_events_record_actor_and_preserve_order(self):
        trip = self.planned()
        TripService.replan(trip.pk, {'route_destination': 'Дрогобич'}, actor=self.manager)
        TripService.start(trip.pk, self.now - timedelta(hours=1), actor=self.manager)
        TripService.complete(trip.pk, 10120, actor=self.manager)
        entries = AuditEntry.objects.filter(entity_type='trips.trip', entity_id=trip.pk).order_by('id')
        self.assertEqual(list(entries.values_list('event_name', flat=True)),
                         ['trip.planned', 'trip.replanned', 'trip.started', 'trip.completed'])
        self.assertEqual(set(entries.values_list('actor_id', flat=True)), {self.manager.pk})
        self.assertEqual(entries.last().details['end_odometer_km'], 10120)

    def test_invalid_or_repeated_action_publishes_nothing(self):
        trip = self.planned()
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            with self.assertRaises(Conflict):
                TripService.complete(trip.pk, 10120)
        self.assertEqual(callbacks, [])
        self.assertEqual(AuditEntry.objects.count(), 1)
        TripService.cancel(trip.pk, 'Зміна плану', actor=self.manager)
        with self.assertRaises(Conflict):
            TripService.cancel(trip.pk, 'Повторення', actor=self.manager)
        self.assertEqual(AuditEntry.objects.filter(event_name='trip.cancelled').count(), 1)

    def test_outer_rollback_removes_audit_and_reminder_callback(self):
        trip = self.planned()
        before = AuditEntry.objects.count()
        with patch('apps.reminders.services.ReminderService.check_all') as check:
            with self.captureOnCommitCallbacks(execute=True) as callbacks:
                with self.assertRaises(RuntimeError), transaction.atomic():
                    TripService.start(trip.pk, actor=self.manager)
                    raise RuntimeError('outer operation failed')
            check.assert_not_called()
        self.assertEqual(callbacks, [])
        self.assertEqual(AuditEntry.objects.count(), before)
        trip.refresh_from_db()
        self.assertEqual(trip.status, 'PLANNED')

    def test_audit_failure_rolls_back_completion_and_odometer(self):
        trip = self.planned()
        TripService.start(trip.pk, self.now - timedelta(hours=1))
        with patch.object(AuditLogObserver, 'update', side_effect=RuntimeError('audit unavailable')):
            with self.assertRaises(RuntimeError):
                TripService.complete(trip.pk, 10120)
        trip.refresh_from_db()
        self.vehicle.refresh_from_db()
        self.assertEqual(trip.status, 'IN_PROGRESS')
        self.assertIsNone(trip.end_odometer_km)
        self.assertEqual(self.vehicle.odometer_km, 10000)
        self.assertFalse(AuditEntry.objects.filter(event_name='trip.completed').exists())

    def test_event_redelivery_keeps_one_audit_and_deduplicated_notifications(self):
        self.driver.license_valid_until = self.today
        self.driver.save()
        event = DomainEvent('trip.completed', 'trips.trip', 123, actor_id=self.manager.pk)
        with self.captureOnCommitCallbacks(execute=True):
            publisher.notify(event)
            publisher.notify(event)
        self.assertEqual(AuditEntry.objects.filter(event_id=event.event_id).count(), 1)
        self.assertEqual(Reminder.objects.filter(driver=self.driver).count(), 1)
        self.assertEqual(Notification.objects.count(), 2)

    def test_reminder_observer_waits_for_commit(self):
        with patch('apps.reminders.services.ReminderService.check_all') as check:
            with self.captureOnCommitCallbacks(execute=True):
                self.planned()
                check.assert_not_called()
            check.assert_called_once_with()

    def test_broken_reminder_still_returns_successful_api_response(self):
        trip = self.planned()
        with patch('apps.reminders.services.ReminderService.check_all', autospec=True, side_effect=RuntimeError('reminders unavailable')):
            with self.assertLogs('django.test', level='ERROR'):
                with self.captureOnCommitCallbacks(execute=True):
                    response = self.client.post(f'/api/v1/trips/{trip.pk}/start/', {}, format='json')
        self.assertEqual(response.status_code, 200)
        trip.refresh_from_db()
        self.assertEqual(trip.status, 'IN_PROGRESS')
        self.assertTrue(AuditEntry.objects.filter(event_name='trip.started').exists())

    def test_completion_refreshes_mileage_reminder_through_observer(self):
        MaintenancePlan.objects.create(vehicle=self.vehicle, title='ТО', due_odometer_km=10100)
        trip = self.planned()
        TripService.start(trip.pk, self.now - timedelta(hours=1))
        with self.captureOnCommitCallbacks(execute=True):
            TripService.complete(trip.pk, 10120)
        self.assertTrue(Reminder.objects.filter(maintenance_plan__vehicle=self.vehicle,
                                               severity='OVERDUE', is_active=True).exists())

    def test_maintenance_events_include_actor_and_result(self):
        plan = MaintenanceService.plan({'vehicle': self.vehicle, 'title': 'ТО', 'due_date': self.today}, actor=self.manager)
        MaintenanceService.update(plan.pk, {'title': 'Планове ТО'}, actor=self.manager)
        MaintenanceService.start(plan.pk, actor=self.manager)
        MaintenanceService.complete(plan.pk, {'work_description': 'Огляд', 'result_condition': 'SERVICEABLE'}, self.manager)
        events = AuditEntry.objects.filter(entity_type='maintenance.maintenanceplan', entity_id=plan.pk).order_by('id')
        self.assertEqual(list(events.values_list('event_name', flat=True)),
                         ['maintenance.planned', 'maintenance.updated', 'maintenance.started', 'maintenance.completed'])
        self.assertEqual(set(events.values_list('actor_id', flat=True)), {self.manager.pk})
        self.assertEqual(events.last().details['record_id'], MaintenanceRecord.objects.get(plan=plan).pk)

    def test_failed_maintenance_discards_event_and_callback(self):
        plan = MaintenanceService.plan({'vehicle': self.vehicle, 'title': 'ТО', 'due_date': self.today})
        MaintenanceService.start(plan.pk)
        before = AuditEntry.objects.count()
        with patch.object(AuditLogObserver, 'update', side_effect=RuntimeError('audit unavailable')):
            with self.captureOnCommitCallbacks(execute=False) as callbacks:
                with self.assertRaises(RuntimeError):
                    MaintenanceService.complete(plan.pk, {'work_description': 'Огляд',
                                                'result_condition': 'SERVICEABLE'}, self.manager)
        self.assertEqual(callbacks, [])
        self.assertEqual(AuditEntry.objects.count(), before)
        self.assertFalse(MaintenanceRecord.objects.exists())
        plan.refresh_from_db()
        self.vehicle.refresh_from_db()
        self.assertEqual(plan.status, 'IN_PROGRESS')
        self.assertEqual(self.vehicle.technical_condition, 'IN_MAINTENANCE')

    def test_audit_api_is_manager_only_and_read_only(self):
        trip = self.planned()
        entry = AuditEntry.objects.get(entity_id=trip.pk)
        for method, path in [('post', '/api/v1/audit-entries/'),
                             ('patch', f'/api/v1/audit-entries/{entry.pk}/'),
                             ('put', f'/api/v1/audit-entries/{entry.pk}/'),
                             ('delete', f'/api/v1/audit-entries/{entry.pk}/')]:
            self.assertEqual(getattr(self.client, method)(path, {}, format='json').status_code, 405)
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get('/api/v1/audit-entries/').status_code, 403)
        self.assertEqual(self.client.get(f'/api/v1/audit-entries/{entry.pk}/').status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get('/api/v1/audit-entries/').status_code, 403)

    def test_audit_api_filters_pagination_and_get_side_effects(self):
        trip = self.planned()
        TripService.cancel(trip.pk, 'Зміна плану')
        for index in range(51):
            AuditLogObserver().update(DomainEvent('trip.planned', 'trips.trip', index + 1000))
        before = AuditEntry.objects.count()
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            response = self.client.get('/api/v1/audit-entries/')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(len(response.data['results']), 50)
            self.assertIsNotNone(response.data['next'])
            response = self.client.get(f'/api/v1/audit-entries/?entity_type=trips.trip&entity_id={trip.pk}&event_name=trip.cancelled')
            self.assertEqual(response.data['count'], 1)
            self.assertIsNone(response.data['results'][0]['actor_name'])
        self.assertEqual(callbacks, [])
        self.assertEqual(AuditEntry.objects.count(), before)
        self.assertEqual(self.client.get('/api/v1/audit-entries/?entity_id=bad').status_code, 400)

    def test_api_uses_authenticated_actor(self):
        trip = self.planned()
        self.client.post(f'/api/v1/trips/{trip.pk}/start/', {}, format='json')
        self.assertEqual(AuditEntry.objects.get(event_name='trip.started').actor_id, self.manager.pk)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CommitObserverTests(Fixtures, TransactionTestCase):
    def test_real_commit_refreshes_reminders_and_keeps_audit(self):
        self.driver.license_valid_until = self.today
        self.driver.save()
        with transaction.atomic():
            self.planned()
            self.assertFalse(Notification.objects.exists())
            self.assertEqual(AuditEntry.objects.count(), 1)
        self.assertEqual(Notification.objects.count(), 2)

    def test_real_rollback_discards_both_observers_results(self):
        with self.assertRaises(RuntimeError), transaction.atomic():
            self.planned()
            raise RuntimeError('rollback')
        self.assertFalse(Trip.objects.exists())
        self.assertFalse(AuditEntry.objects.exists())
        self.assertFalse(Notification.objects.exists())
