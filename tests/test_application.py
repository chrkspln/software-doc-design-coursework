from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, date, time, timezone as utc
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch
from zoneinfo import ZoneInfo
from django.contrib.auth.models import User, Group
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction, connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from apps.common.errors import Conflict
from apps.fleet.models import Vehicle
from apps.drivers.models import Driver, MedicalExam
from apps.trips.models import Trip
from apps.trips.services import TripService, preflight
from apps.maintenance.models import MaintenancePlan, MaintenanceRecord
from apps.maintenance.services import MaintenanceService
from apps.compliance.models import InsurancePolicy
from apps.expenses.models import Expense
from apps.expenses.services import ExpenseService
from apps.reminders.models import Reminder, Notification
from apps.reminders.services import ReminderService
from apps.reminders.strategies import DateDueStrategy, MileageDueStrategy, DueContext, DueStatus
from apps.reports.reports import UtilizationReport, ExpenseReport, UsageReport
from apps.audit.models import AuditEntry


class Fixtures:
    def setUp(self):
        self.now = timezone.now()
        self.today = timezone.localdate(self.now)
        self.manager = User.objects.create_user('manager', password='Password27!')
        self.manager.groups.add(Group.objects.get_or_create(name='MANAGER')[0])
        self.user = User.objects.create_user('driver', password='Password27!')
        self.user.groups.add(Group.objects.get_or_create(name='DRIVER')[0])
        self.vehicle = Vehicle.objects.create(vin='WVWZZZ1JZXW000001', registration_number='DEMO-1', make='Ford', model='Transit', manufacture_year=2020, odometer_km=10000, activated_at=self.now-timedelta(days=60))
        self.vehicle2 = Vehicle.objects.create(vin='WVWZZZ1JZXW000002', registration_number='DEMO-2', make='Ford', model='Focus', manufacture_year=2021, activated_at=self.now-timedelta(days=60))
        self.driver = Driver.objects.create(user=self.user, full_name='Водій А', license_number='TEST-1', license_categories=['B'], license_issued_on=self.today-timedelta(days=500), license_valid_until=self.today+timedelta(days=100), experience_started_on=self.today-timedelta(days=800))
        self.driver2 = Driver.objects.create(full_name='Водій Б', license_number='TEST-2', license_categories=['B'], license_valid_until=self.today+timedelta(days=100), experience_started_on=self.today-timedelta(days=800))
        self.client = APIClient()
        self.client.force_authenticate(self.manager)

    def planned(self, vehicle=None, driver=None, start=None, end=None):
        start = start or self.now-timedelta(hours=2)
        return TripService.plan({'vehicle': vehicle or self.vehicle, 'driver': driver or self.driver,
            'route_origin':'Львів','route_destination':'Стрий','planned_start_at':start,
            'planned_end_at':end or start+timedelta(hours=4)},self.manager)

    def completed(self, start, end, vehicle=None, driver=None, distance=120):
        return Trip.objects.create(vehicle=vehicle or self.vehicle, driver=driver or self.driver,
            route_origin='Львів',route_destination='Стрий',planned_start_at=start,planned_end_at=end,
            actual_start_at=start,actual_end_at=end,start_odometer_km=10000,end_odometer_km=10000+distance,
            status='COMPLETED',created_by=self.manager)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ApplicationTests(Fixtures, TestCase):
    def test_anonymous_api_denied(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get('/api/v1/vehicles/').status_code,403)

    def test_login_and_real_csrf_protection(self):
        client=APIClient(enforce_csrf_checks=True)
        response=client.get('/login/')
        self.assertContains(response,'csrfmiddlewaretoken')
        token=client.cookies['csrftoken'].value
        response=client.post('/login/',{'username':'manager','password':'Password27!','csrfmiddlewaretoken':token})
        self.assertEqual(response.status_code,302)
        trip=self.planned()
        self.assertEqual(client.post(f'/api/v1/trips/{trip.pk}/start/',{},format='json').status_code,403)
        token=client.cookies['csrftoken'].value
        self.assertEqual(client.post(f'/api/v1/trips/{trip.pk}/start/',{},format='json',HTTP_X_CSRFTOKEN=token).status_code,200)

    def test_driver_only_own_trips_and_profile(self):
        own=self.planned()
        other=self.planned(self.vehicle2,self.driver2)
        self.client.force_authenticate(self.user)
        response=self.client.get(f'/api/v1/my/trips/?driver_id={self.driver2.pk}')
        self.assertEqual([r['id'] for r in response.data['results']],[own.pk])
        self.assertNotIn('created_by',response.data['results'][0])
        self.assertEqual(self.client.get(f'/api/v1/my/trips/{other.pk}/').status_code,404)
        for path in ['vehicles','drivers','medical-exams','trips','expenses','reminders','reports/utilization']:
            self.assertEqual(self.client.get('/api/v1/'+path+'/').status_code,403,path)
        self.assertEqual(self.client.post(f'/api/v1/trips/{own.pk}/start/',{},format='json').status_code,403)
        self.assertEqual(self.client.get('/api/v1/me/').data['driver']['id'],self.driver.pk)

    def test_unlinked_and_inactive_driver_denied(self):
        self.client.force_authenticate(self.user)
        self.driver.is_active=False;self.driver.save()
        self.assertEqual(self.client.get('/api/v1/me/').status_code,403)
        self.driver.is_active=True;self.driver.user=None;self.driver.save()
        self.assertEqual(self.client.get('/api/v1/my/trips/').status_code,403)

    def test_protected_fields_cannot_be_patched(self):
        self.assertEqual(self.client.patch(f'/api/v1/vehicles/{self.vehicle.pk}/',{'odometer_km':1},format='json').status_code,400)
        trip=self.planned()
        self.assertEqual(self.client.patch(f'/api/v1/trips/{trip.pk}/',{'status':'COMPLETED'},format='json').status_code,400)
        self.assertEqual(self.client.patch(f'/api/v1/drivers/{self.driver.pk}/',{'user':self.manager.pk},format='json').status_code,400)

    def test_duplicate_vin_rejected(self):
        data={'vin':self.vehicle.vin,'registration_number':'OTHER','make':'Ford','model':'Focus','manufacture_year':2020,'activated_at':self.now.isoformat()}
        self.assertEqual(self.client.post('/api/v1/vehicles/',data,format='json').status_code,400)

    def test_overdue_maintenance_and_missing_documents_warn_not_block(self):
        MaintenancePlan.objects.create(vehicle=self.vehicle,title='ТО',due_date=self.today-timedelta(days=1))
        trip=self.planned()
        result=preflight(trip)
        self.assertFalse(result['blockers'])
        self.assertGreaterEqual(len(result['warnings']),4)
        self.assertEqual(TripService.start(trip.pk).status,'IN_PROGRESS')

    def test_missing_expired_future_or_wrong_category_license_blocks(self):
        trip=self.planned()
        variants=[{'license_number':None},{'license_valid_until':self.today-timedelta(days=1)},
                  {'license_issued_on':self.today+timedelta(days=1)},{'license_categories':['C']}]
        for changes in variants:
            original={k:getattr(self.driver,k) for k in changes}
            for k,v in changes.items():setattr(self.driver,k,v)
            self.driver.save()
            with self.assertRaises(Conflict):TripService.start(trip.pk)
            for k,v in original.items():setattr(self.driver,k,v)
            self.driver.save()

    def test_last_valid_license_day_allowed(self):
        self.driver.license_valid_until=self.today;self.driver.save()
        trip=self.planned()
        self.assertEqual(TripService.start(trip.pk).status,'IN_PROGRESS')

    def test_bad_technical_condition_blocks(self):
        trip=self.planned();self.vehicle.technical_condition='NEEDS_REPAIR';self.vehicle.save()
        with self.assertRaises(Conflict):TripService.start(trip.pk)

    def test_overlap_denied_and_adjacent_allowed(self):
        trip=self.planned()
        with self.assertRaises(Conflict):self.planned()
        next_trip=self.planned(start=trip.planned_end_at,end=trip.planned_end_at+timedelta(hours=2))
        self.assertEqual(next_trip.status,'PLANNED')

    def test_database_rejects_overlap_even_without_service(self):
        trip=self.planned()
        with self.assertRaises(IntegrityError),transaction.atomic():
            Trip.objects.create(vehicle=self.vehicle,driver=self.driver2,created_by=self.manager,
                route_origin='А',route_destination='Б',planned_start_at=trip.planned_start_at,planned_end_at=trip.planned_end_at)

    def test_overrun_active_trip_blocks_later_trip(self):
        earlier=self.planned(start=self.now-timedelta(hours=4),end=self.now-timedelta(hours=1))
        TripService.start(earlier.pk,self.now-timedelta(hours=4))
        later=self.planned(start=self.now,end=self.now+timedelta(hours=1))
        with self.assertRaises(Conflict):TripService.start(later.pk)

    def test_trip_completion_updates_odometer_once(self):
        trip=self.planned();TripService.start(trip.pk,self.now-timedelta(hours=2))
        with self.assertRaises(ValidationError):TripService.complete(trip.pk,9999)
        completed=TripService.complete(trip.pk,10120)
        self.assertEqual(completed.distance_km,120)
        with self.assertRaises(Conflict):TripService.complete(trip.pk,10240)
        self.vehicle.refresh_from_db();self.assertEqual(self.vehicle.odometer_km,10120)

    def test_future_actual_times_rejected(self):
        trip=self.planned()
        with self.assertRaises(ValidationError):TripService.start(trip.pk,self.now+timedelta(hours=1))

    def test_cancel_preserves_history_and_releases_reservation(self):
        trip=self.planned();TripService.cancel(trip.pk,'Зміна плану')
        self.assertEqual(self.planned().status,'PLANNED')
        trip.refresh_from_db();self.assertEqual(trip.status,'CANCELLED')

    def test_maintenance_expense_recurrence_and_no_double_complete(self):
        plan=MaintenanceService.plan({'vehicle':self.vehicle,'title':'ТО','due_odometer_km':10000,'repeat_km':1000})
        MaintenanceService.start(plan.pk)
        MaintenanceService.complete(plan.pk,{'work_description':'Заміна мастила','result_condition':'SERVICEABLE','amount':Decimal('2000')},self.manager)
        self.assertEqual(MaintenanceRecord.objects.count(),1)
        self.assertEqual(Expense.objects.count(),1)
        self.assertTrue(MaintenancePlan.objects.filter(status='PLANNED',due_odometer_km=11000).exists())
        with self.assertRaises(Conflict):MaintenanceService.complete(plan.pk,{'work_description':'Ще раз','result_condition':'SERVICEABLE'},self.manager)

    def test_failed_maintenance_expense_rolls_back_all_changes(self):
        plan=MaintenanceService.plan({'vehicle':self.vehicle,'title':'ТО','due_date':self.today})
        MaintenanceService.start(plan.pk)
        with self.assertRaises(IntegrityError):
            MaintenanceService.complete(plan.pk,{'work_description':'Ремонт','result_condition':'SERVICEABLE','amount':Decimal('-1')},self.manager)
        plan.refresh_from_db();self.assertEqual(plan.status,'IN_PROGRESS')
        self.assertFalse(MaintenanceRecord.objects.exists());self.assertFalse(Expense.objects.exists())

    def test_expense_source_vehicle_must_match(self):
        trip=self.planned()
        with self.assertRaises(ValidationError):ExpenseService.record({'vehicle':self.vehicle2,'trip':trip,'category':'FUEL','amount':100,'incurred_on':self.today},self.manager)

    def test_reminders_deduplicated_read_does_not_resolve(self):
        self.driver.license_valid_until=self.today+timedelta(days=3);self.driver.save()
        ReminderService.check_all();count=Notification.objects.count()
        ReminderService.check_all();self.assertEqual(Notification.objects.count(),count)
        notification=Notification.objects.get(recipient=self.user)
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.post(f'/api/v1/notifications/{notification.pk}/read/').status_code,200)
        notification.reminder.refresh_from_db();self.assertTrue(notification.reminder.is_active)
        other=Notification.objects.get(recipient=self.manager)
        self.assertEqual(self.client.post(f'/api/v1/notifications/{other.pk}/read/').status_code,404)
        first=self.client.get(f'/api/v1/notifications/{notification.pk}/').data['read_at']
        self.client.post(f'/api/v1/notifications/{notification.pk}/read/')
        self.assertEqual(self.client.get(f'/api/v1/notifications/{notification.pk}/').data['read_at'],first)

    def test_new_reminder_episode_and_severity(self):
        self.driver.license_valid_until=self.today+timedelta(days=3);self.driver.save();ReminderService.check_all()
        reminder=Reminder.objects.get(driver=self.driver)
        self.assertEqual(reminder.episode_no,1)
        self.driver.license_valid_until=self.today+timedelta(days=100);self.driver.save();ReminderService.check_all()
        self.driver.license_valid_until=self.today-timedelta(days=1);self.driver.save();ReminderService.check_all()
        reminder.refresh_from_db();self.assertEqual(reminder.episode_no,2)
        self.assertEqual(reminder.severity,'OVERDUE')
        self.assertEqual(Notification.objects.filter(recipient=self.user).count(),2)

    def test_future_policy_does_not_hide_current_gap(self):
        old=InsurancePolicy.objects.create(vehicle=self.vehicle,policy_number='OLD',insurer='Demo',valid_from=self.today-timedelta(days=20),valid_until=self.today-timedelta(days=1),created_by=self.manager)
        InsurancePolicy.objects.create(vehicle=self.vehicle,policy_number='FUTURE',insurer='Demo',valid_from=self.today+timedelta(days=5),valid_until=self.today+timedelta(days=100),created_by=self.manager)
        ReminderService.check_all();self.assertTrue(Reminder.objects.get(insurance_policy=old).is_active)

    def test_strategies_boundary_semantics(self):
        self.assertEqual(DateDueStrategy().evaluate(DueContext(self.today,self.today,is_valid_until=True)),DueStatus.DUE_SOON)
        self.assertEqual(DateDueStrategy().evaluate(DueContext(self.today,self.today)),DueStatus.DUE)
        self.assertEqual(MileageDueStrategy().evaluate(DueContext(self.today,odometer_km=100,due_odometer_km=100)),DueStatus.DUE)
        self.assertEqual(MileageDueStrategy().evaluate(DueContext(self.today,odometer_km=101,due_odometer_km=100)),DueStatus.OVERDUE)

    def test_utilization_clipping_and_interval_union(self):
        start=datetime(2026,1,10,tzinfo=ZoneInfo('Europe/Kyiv'))
        self.completed(start-timedelta(hours=2),start+timedelta(hours=4))
        self.completed(start+timedelta(hours=3),start+timedelta(hours=6))
        result=UtilizationReport().generate({'from':'2026-01-10','to':'2026-01-10','vehicle_id':self.vehicle.pk},as_of=start+timedelta(days=2))
        # Move activation before this fixed test interval.
        self.vehicle.activated_at=start-timedelta(days=30);self.vehicle.save()
        result=UtilizationReport().generate({'from':'2026-01-10','to':'2026-01-10','vehicle_id':self.vehicle.pk},as_of=start+timedelta(days=2))
        self.assertEqual(result['totals']['busy_hours'],6)
        self.assertEqual(result['totals']['calendar_hours'],24)
        self.assertEqual(result['totals']['utilization_percent'],25)

    def test_utilization_weighted_fleet_percentage(self):
        start=datetime(2026,1,10,tzinfo=ZoneInfo('Europe/Kyiv'))
        self.vehicle.activated_at=start;self.vehicle.save()
        self.vehicle2.activated_at=start+timedelta(hours=12);self.vehicle2.save()
        self.completed(start,start+timedelta(hours=6))
        self.completed(start+timedelta(hours=12),start+timedelta(hours=18),vehicle=self.vehicle2,driver=self.driver2)
        totals=UtilizationReport().generate({'from':'2026-01-10','to':'2026-01-10'},as_of=start+timedelta(days=2))['totals']
        self.assertEqual(totals['busy_hours'],12);self.assertEqual(totals['calendar_hours'],36)
        self.assertEqual(totals['utilization_percent'],33.33)

    def test_utilization_dst_and_future_no_division_by_zero(self):
        self.vehicle.activated_at=datetime(2025,1,1,tzinfo=utc.utc);self.vehicle.save()
        result=UtilizationReport().generate({'from':'2026-03-29','to':'2026-03-29','vehicle_id':self.vehicle.pk},as_of=datetime(2026,4,1,tzinfo=utc.utc))
        self.assertEqual(result['totals']['calendar_hours'],23)
        result=UtilizationReport().generate({'from':'2027-01-01','to':'2027-01-01','vehicle_id':self.vehicle.pk},as_of=self.now)
        self.assertIsNone(result['totals']['utilization_percent'])

    def test_expense_report_does_not_count_policy_twice(self):
        for category,amount in [('FUEL',1500),('REPAIR',2000),('INSURANCE',3000)]:
            Expense.objects.create(vehicle=self.vehicle,category=category,amount=amount,incurred_on=self.today,created_by=self.manager)
        report=ExpenseReport().generate({'from':str(self.today),'to':str(self.today)})
        self.assertEqual(report['totals']['amount'],'6500.00')

    def test_usage_report_completion_attribution(self):
        start=self.now-timedelta(hours=4)
        self.completed(start,start+timedelta(hours=1),distance=120)
        self.completed(start+timedelta(hours=2),self.now,distance=80)
        result=UsageReport().generate({'from':str(self.today-timedelta(days=1)),'to':str(self.today)})
        self.assertEqual(result['totals']['total_distance_km'],200)
        self.assertEqual(result['totals']['average_distance_km'],100)

    def test_get_requests_do_not_create_notifications(self):
        count=Notification.objects.count()
        for path in ['dashboard','notifications','reminders']:
            self.assertEqual(self.client.get('/api/v1/'+path+'/').status_code,200)
        self.assertEqual(Notification.objects.count(),count)

    def test_after_commit_reminder_failure_does_not_undo_trip(self):
        trip=self.planned()
        def broken_callback():
            raise RuntimeError('test callback failure')
        with patch('apps.reminders.services.ReminderService.check_all',new=broken_callback):
            with self.assertLogs('django.test',level='ERROR'):
                with self.captureOnCommitCallbacks(execute=True):
                    TripService.start(trip.pk,self.now-timedelta(hours=1))
        trip.refresh_from_db();self.assertEqual(trip.status,'IN_PROGRESS')

    def test_preflight_get_does_not_modify_trip(self):
        trip=self.planned();before=trip.updated_at
        response=self.client.get(f'/api/v1/trips/{trip.pk}/preflight/')
        self.assertEqual(response.status_code,200)
        self.assertIn('blockers',response.data)
        trip.refresh_from_db();self.assertEqual(trip.updated_at,before)

    def test_reports_validate_dates_and_driver_filter(self):
        for params in ['from=bad&to=2026-01-01','from=2026-02-01&to=2026-01-01',
                       'from=2026-01-01&to=2026-01-02&driver_id=1']:
            self.assertEqual(self.client.get('/api/v1/reports/utilization/?'+params).status_code,400)

    def test_new_recipient_gets_current_reminder_once(self):
        self.driver.license_valid_until=self.today;self.driver.save();ReminderService.check_all()
        new=User.objects.create_user('new-manager')
        new.groups.add(Group.objects.get(name='MANAGER'))
        ReminderService.check_all();ReminderService.check_all()
        self.assertEqual(Notification.objects.filter(recipient=new).count(),1)

    def test_driver_account_link_requires_admin(self):
        response=self.client.post(f'/api/v1/drivers/{self.driver2.pk}/link-account/',{'user_id':self.user.pk},format='json')
        self.assertEqual(response.status_code,403)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ConcurrencyTests(Fixtures, TransactionTestCase):
    def run_parallel(self, funcs):
        barrier=Barrier(len(funcs))
        def work(fn):
            connections.close_all()
            try:
                barrier.wait(timeout=5)
                fn()
                return 'ok'
            except (Conflict,IntegrityError):return 'conflict'
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=len(funcs)) as pool:
            return list(pool.map(work,funcs))

    def test_two_simultaneous_reservations_only_one_succeeds(self):
        result=self.run_parallel([self.planned,self.planned])
        self.assertEqual(sorted(result),['conflict','ok'])
        self.assertEqual(Trip.objects.count(),1)

    def test_trip_and_maintenance_cannot_start_together(self):
        trip=self.planned()
        plan=MaintenancePlan.objects.create(vehicle=self.vehicle,title='ТО',due_date=self.today)
        result=self.run_parallel([lambda:TripService.start(trip.pk),lambda:MaintenanceService.start(plan.pk)])
        self.assertEqual(sorted(result),['conflict','ok'])

    def test_concurrent_reminder_checks_do_not_duplicate(self):
        self.driver.license_valid_until=self.today;self.driver.save()
        result=self.run_parallel([ReminderService.check_all,ReminderService.check_all])
        self.assertEqual(result,['ok','ok'])
        self.assertEqual(Reminder.objects.filter(driver=self.driver).count(),1)
        self.assertEqual(Notification.objects.count(),2)

    def test_simultaneous_completions_update_odometer_once(self):
        trip = self.planned()
        TripService.start(trip.pk, self.now - timedelta(hours=1))
        result = self.run_parallel([
            lambda: TripService.complete(trip.pk, 10120),
            lambda: TripService.complete(trip.pk, 10240),
        ])
        self.assertEqual(sorted(result), ['conflict', 'ok'])
        trip.refresh_from_db()
        self.vehicle.refresh_from_db()
        self.assertEqual(trip.status, 'COMPLETED')
        self.assertEqual(self.vehicle.odometer_km, trip.end_odometer_km)
        self.assertEqual(AuditEntry.objects.filter(event_name='trip.completed').count(), 1)

    def test_start_and_cancel_cannot_both_succeed(self):
        trip = self.planned()
        result = self.run_parallel([
            lambda: TripService.start(trip.pk),
            lambda: TripService.cancel(trip.pk, 'Зміна плану'),
        ])
        self.assertEqual(sorted(result), ['conflict', 'ok'])
        trip.refresh_from_db()
        self.assertIn(trip.status, ['IN_PROGRESS', 'CANCELLED'])
        self.assertEqual(AuditEntry.objects.filter(event_name__in=['trip.started', 'trip.cancelled']).count(), 1)
