from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.db import transaction
from apps.common.errors import Conflict
from apps.common.services import save_validated, refresh_reminders
from .models import Driver, MedicalExam, LICENSE_CATEGORIES


def validate_driver(obj):
    if not isinstance(obj.license_categories, list) or any(x not in LICENSE_CATEGORIES for x in obj.license_categories):
        raise ValidationError({'license_categories': 'Вкажіть список допустимих категорій посвідчення.'})
    obj.license_number = obj.license_number or None
    return save_validated(obj)


class DriverService:
    @staticmethod
    @transaction.atomic
    def create(data):
        obj = validate_driver(Driver(**data))
        refresh_reminders()
        return obj

    @staticmethod
    @transaction.atomic
    def update(pk, data):
        obj = Driver.objects.select_for_update().get(pk=pk)
        if data.get('is_active') is False and obj.trips.filter(status__in=['PLANNED', 'IN_PROGRESS']).exists():
            raise Conflict('Водій має незавершені або заплановані рейси.')
        for key, value in data.items():
            setattr(obj, key, value)
        validate_driver(obj)
        refresh_reminders()
        return obj

    @staticmethod
    @transaction.atomic
    def add_medical_exam(data):
        Driver.objects.select_for_update().get(pk=data['driver'].pk)
        obj = save_validated(MedicalExam(**data))
        refresh_reminders()
        return obj


class DriverAccountService:
    @staticmethod
    @transaction.atomic
    def link_account(driver_id, user_id):
        driver = Driver.objects.select_for_update().get(pk=driver_id)
        user = User.objects.select_for_update().get(pk=user_id)
        if user.is_superuser or user.is_staff or user.groups.filter(name='MANAGER').exists():
            raise Conflict('Для водія потрібен окремий обліковий запис без адміністративних прав.')
        if driver.user_id not in (None, user.pk) or Driver.objects.exclude(pk=driver.pk).filter(user=user).exists():
            raise Conflict('Водій або обліковий запис уже має іншу прив’язку.')
        driver.user = user
        driver.save()
        user.groups.add(Group.objects.get_or_create(name='DRIVER')[0])
        refresh_reminders()
        return driver
