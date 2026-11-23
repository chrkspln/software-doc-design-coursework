from datetime import timedelta
from django.contrib.auth.models import User, Group
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from apps.fleet.models import Vehicle
from apps.fleet.services import VehicleService
from apps.drivers.services import DriverService, DriverAccountService
from apps.drivers.models import Driver
from apps.trips.services import TripService
from apps.compliance.services import ComplianceService
from apps.maintenance.services import MaintenanceService
from apps.expenses.services import ExpenseService


class Command(BaseCommand):
    help = 'Створити синтетичні демонстраційні дані лише в порожньому автопарку.'

    @transaction.atomic
    def handle(self, *args, **options):
        if Vehicle.objects.exists() or Driver.objects.exists() or User.objects.filter(username__in=['admin', 'manager', 'driver', 'driver2']).exists():
            self.stdout.write('Дані вже існують; нічого не змінено. Для нового прикладу використайте окрему порожню БД.')
            return
        manager_group, _ = Group.objects.get_or_create(name='MANAGER')
        Group.objects.get_or_create(name='DRIVER')
        password = 'FleetDemo27!'
        admin = User.objects.create_superuser('admin', password=password)
        manager = User.objects.create_user('manager', password=password)
        manager.groups.add(manager_group)
        users = [User.objects.create_user(name, password=password) for name in ['driver', 'driver2']]
        now = timezone.now().replace(microsecond=0)
        today = timezone.localdate(now)
        vehicles = []
        for i, (make, model, number) in enumerate([('Ford', 'Transit', 'ВС 1027 АА'), ('Škoda', 'Octavia', 'ВС 2041 КС'), ('Renault', 'Master', 'ВС 3088 МІ')]):
            vehicles.append(VehicleService.create({'vin': f'WVWZZZ1JZXW{i:06d}', 'registration_number': number,
                'make': make, 'model': model, 'manufacture_year': 2020+i, 'required_license_category': 'B',
                'odometer_km': 50000+i*18000, 'activated_at': now-timedelta(days=30),
                'technical_condition': 'NEEDS_REPAIR' if i==2 else 'SERVICEABLE'}))
        drivers = []
        for i,name in enumerate(['Олексій Мельник', 'Ірина Коваль', 'Андрій Бойко']):
            driver = DriverService.create({'full_name': name, 'phone': f'+38067000000{i}', 'license_number': f'DEMO-{i+1:03}',
                'license_categories': ['B'], 'license_issued_on': today-timedelta(days=730),
                'license_valid_until': today+timedelta(days=[365,3,-2][i]), 'experience_started_on': today-timedelta(days=365*5)})
            if i<2: DriverAccountService.link_account(driver.pk, users[i].pk)
            DriverService.add_medical_exam({'driver': driver, 'examined_on': today-timedelta(days=30),
                'valid_until': today+timedelta(days=5 if i==1 else 180), 'result': 'FIT'})
            drivers.append(driver)
        for i,v in enumerate(vehicles):
            ComplianceService.add_policy({'vehicle':v,'policy_number':f'DEMO-POL-{i+1}','insurer':'Демо Страхування',
                'valid_from':today-timedelta(days=100),'valid_until':today+timedelta(days=4 if i==1 else 265)}, manager, amount=3000 if i==0 else None)
            ComplianceService.add_inspection({'vehicle':v,'inspected_on':today-timedelta(days=60),'valid_until':today+timedelta(days=120),'result':'PASSED'})
        completed=[]
        for i,(distance,hours) in enumerate([(120,3),(80,4)]):
            start=now-timedelta(days=3-i)
            trip=TripService.plan({'vehicle':vehicles[0],'driver':drivers[0],'route_origin':'Львів',
                'route_destination':['Стрий','Дрогобич'][i],'planned_start_at':start,'planned_end_at':start+timedelta(hours=hours)},manager)
            TripService.start(trip.pk,start)
            trip=TripService.complete(trip.pk,vehicles[0].odometer_km+sum([120,80][:i+1]),start+timedelta(hours=hours))
            completed.append(trip)
        TripService.plan({'vehicle':vehicles[0],'driver':drivers[0],'route_origin':'Львів','route_destination':'Тернопіль',
            'planned_start_at':now+timedelta(days=1),'planned_end_at':now+timedelta(days=1,hours=5)},manager)
        active=TripService.plan({'vehicle':vehicles[1],'driver':drivers[1],'route_origin':'Львів','route_destination':'Золочів',
            'planned_start_at':now-timedelta(hours=2),'planned_end_at':now+timedelta(hours=2)},manager)
        TripService.start(active.pk,now-timedelta(hours=2))
        MaintenanceService.plan({'vehicle':vehicles[0],'title':'Заміна мастила та фільтрів','due_odometer_km':50100,'repeat_km':10000})
        MaintenanceService.plan({'vehicle':vehicles[1],'title':'Сезонна діагностика','due_date':today+timedelta(days=5)})
        ExpenseService.record({'vehicle':vehicles[0],'category':'FUEL','amount':1500,'fuel_liters':30,
            'incurred_on':today,'trip':completed[0],'description':'Заправка, демонстраційні дані'},manager)
        ExpenseService.record({'vehicle':vehicles[0],'category':'REPAIR','amount':2000,'incurred_on':today,'description':'Демо ремонт'},manager)
        call_command('expand_demo', stdout=self.stdout)
        self.stdout.write(self.style.SUCCESS('Демо створено. admin / manager / driver / driver2; пароль FleetDemo27!'))
