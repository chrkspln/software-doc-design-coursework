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
