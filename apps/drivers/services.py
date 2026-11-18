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
