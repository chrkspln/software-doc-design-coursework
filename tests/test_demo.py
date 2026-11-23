from io import StringIO
from datetime import timedelta
from django.contrib.auth.models import User
from django.core.management import call_command, CommandError
from django.test import TestCase, override_settings
from django.utils import timezone
from apps.fleet.models import Vehicle
from apps.drivers.models import Driver, MedicalExam
from apps.compliance.models import InsurancePolicy, TechnicalInspection
from apps.trips.models import Trip
from apps.trips.services import TripService
from .test_application import Fixtures


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class FreshDemoTests(TestCase):
    def test_fresh_seed_contains_ten_vehicles_and_drivers(self):
        call_command('seed_demo', stdout=StringIO())
        self.assertEqual(Vehicle.objects.count(), 10)
        self.assertEqual(Driver.objects.count(), 10)
        self.assertEqual(InsurancePolicy.objects.count(), 10)
        self.assertEqual(TechnicalInspection.objects.count(), 10)
        self.assertEqual(MedicalExam.objects.count(), 10)
        self.assertEqual(User.objects.count(), 4)
        before = (Trip.objects.count(), InsurancePolicy.objects.count(), MedicalExam.objects.count())
        password = User.objects.get(username='manager').password
        call_command('seed_demo', stdout=StringIO())
        call_command('expand_demo', stdout=StringIO())
        self.assertEqual(before, (Trip.objects.count(), InsurancePolicy.objects.count(), MedicalExam.objects.count()))
        self.assertEqual(User.objects.get(username='manager').password, password)
        self.assertEqual(Vehicle.objects.count(), 10)
        self.assertEqual(Driver.objects.count(), 10)

    def test_missing_manager_leaves_database_untouched(self):
        with self.assertRaises(CommandError):
            call_command('expand_demo', stdout=StringIO())
        self.assertFalse(Vehicle.objects.exists())
        self.assertFalse(Driver.objects.exists())


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ExistingDemoTests(Fixtures, TestCase):
    def test_expansion_preserves_existing_records_and_active_trip(self):
        trip = self.planned()
        TripService.start(trip.pk, self.now - timedelta(hours=1))
        self.vehicle2.odometer_km = 98765
        self.vehicle2.technical_condition = 'NEEDS_REPAIR'
        self.vehicle2.save()
        self.driver2.license_valid_until = self.today - timedelta(days=3)
        self.driver2.save()
        vehicles = list(Vehicle.objects.order_by('pk').values())
        drivers = list(Driver.objects.order_by('pk').values())
        users = list(User.objects.order_by('pk').values())
        call_command('expand_demo', stdout=StringIO())
        self.assertEqual(Vehicle.objects.count(), 10)
        self.assertEqual(Driver.objects.count(), 10)
        self.assertEqual(vehicles, list(Vehicle.objects.filter(pk__in=[r['id'] for r in vehicles]).order_by('pk').values()))
        self.assertEqual(drivers, list(Driver.objects.filter(pk__in=[r['id'] for r in drivers]).order_by('pk').values()))
        self.assertEqual(users, list(User.objects.order_by('pk').values()))
        trip.refresh_from_db()
        self.assertEqual(trip.status, 'IN_PROGRESS')
        before = (InsurancePolicy.objects.count(), MedicalExam.objects.count(), Trip.objects.count())
        call_command('expand_demo', stdout=StringIO())
        self.assertEqual(before, (InsurancePolicy.objects.count(), MedicalExam.objects.count(), Trip.objects.count()))

    def test_more_than_ten_records_are_not_removed(self):
        call_command('expand_demo', stdout=StringIO())
        Vehicle.objects.create(vin='WVWZZZ1JZXW999999', registration_number='CUSTOM', make='Ford',
            model='Focus', manufacture_year=2020, activated_at=timezone.now())
        Driver.objects.create(full_name='Власний водій', experience_started_on=self.today)
        call_command('expand_demo', stdout=StringIO())
        self.assertEqual(Vehicle.objects.count(), 11)
        self.assertEqual(Driver.objects.count(), 11)
