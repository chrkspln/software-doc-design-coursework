from datetime import timedelta
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from apps.fleet.models import Vehicle
from apps.fleet.services import VehicleService
from apps.drivers.models import Driver
from apps.drivers.services import DriverService
from apps.compliance.services import ComplianceService


VEHICLES = [
    ('Volkswagen', 'Caddy', 2019),
    ('Toyota', 'Corolla', 2021),
    ('Peugeot', 'Partner', 2020),
    ('Renault', 'Kangoo', 2022),
    ('Dacia', 'Dokker', 2018),
    ('Opel', 'Vivaro', 2020),
    ('Mercedes-Benz', 'Vito', 2021),
    ('Ford', 'Focus', 2019),
    ('Škoda', 'Fabia', 2022),
    ('Citroën', 'Berlingo', 2020),
]
DRIVERS = [
    'Марія Шевченко', 'Дмитро Ткаченко', 'Олена Романюк',
    'Максим Кравчук', 'Наталія Савчук', 'Роман Гнатюк',
    'Софія Левицька', 'Владислав Мороз', 'Катерина Бондар', 'Юрій Литвин',
]


class Command(BaseCommand):
    help = 'Доповнити автопарк до 10 автомобілів і 10 водіїв без зміни наявних записів.'

    @transaction.atomic
    def handle(self, *args, **options):
        actor_id = User.objects.filter(is_active=True).filter(
            Q(is_superuser=True) | Q(groups__name='MANAGER')
        ).order_by('pk').values_list('pk', flat=True).first()
        if actor_id is None:
            raise CommandError('Спочатку створіть адміністратора або запустіть seed_demo.')
        actor = User.objects.select_for_update().get(pk=actor_id)
        now, today = timezone.now(), timezone.localdate()
        vehicle_count, driver_count = Vehicle.objects.count(), Driver.objects.count()
        added_vehicles = added_drivers = 0
        number = 1
        while vehicle_count < 10:
            vin, plate = f'DEMV{number:013d}', f'ВС {4100 + number:04d} МК'
            make, model, year = VEHICLES[(number - 1) % len(VEHICLES)]
            number += 1
            if Vehicle.objects.filter(Q(vin=vin) | Q(registration_number=plate)).exists():
                continue
            vehicle = VehicleService.create({
                'vin': vin, 'registration_number': plate, 'make': make, 'model': model,
                'manufacture_year': year, 'required_license_category': 'B',
                'odometer_km': 25000 + added_vehicles * 6500, 'activated_at': now - timedelta(days=30),
            })
            ComplianceService.add_policy({
                'vehicle': vehicle, 'policy_number': f'DEMO-EXP-POL-{number - 1:03d}',
                'insurer': 'Демо Страхування', 'valid_from': today - timedelta(days=30),
                'valid_until': today + timedelta(days=335),
            }, actor)
            ComplianceService.add_inspection({'vehicle': vehicle, 'inspected_on': today,
                'valid_until': today + timedelta(days=180), 'result': 'PASSED'})
            vehicle_count += 1
            added_vehicles += 1
        number = 1
        while driver_count < 10:
            licence = f'DEMO-EXP-{number:03d}'
            full_name = DRIVERS[(number - 1) % len(DRIVERS)]
            number += 1
            if Driver.objects.filter(license_number=licence).exists():
                continue
            driver = DriverService.create({
                'full_name': full_name, 'phone': f'+38068{number - 1:07d}',
                'license_number': licence, 'license_categories': ['B'],
                'license_issued_on': today - timedelta(days=730),
                'license_valid_until': today + timedelta(days=365),
                'experience_started_on': today - timedelta(days=365 * (3 + added_drivers % 6)),
            })
            DriverService.add_medical_exam({'driver': driver, 'examined_on': today,
                'valid_until': today + timedelta(days=180), 'result': 'FIT'})
            driver_count += 1
            added_drivers += 1
        self.stdout.write(self.style.SUCCESS(
            f'Додано: {added_vehicles} автомобілів і {added_drivers} водіїв. '
            f'Усього: {vehicle_count} автомобілів і {driver_count} водіїв.'
        ))
