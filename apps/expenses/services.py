from django.core.exceptions import ValidationError
from django.db import transaction
from apps.common.services import save_validated
from apps.fleet.models import Vehicle
from .models import Expense


class ExpenseService:
    @staticmethod
    @transaction.atomic
    def record(data, actor):
        Vehicle.objects.select_for_update().get(pk=data['vehicle'].pk)
        sources = [data.get('trip'), data.get('maintenance_record'), data.get('insurance_policy')]
        if sum(s is not None for s in sources) > 1:
            raise ValidationError('Витрата може мати лише одне джерело.')
        for source in sources:
            if source:
                vehicle_id = source.plan.vehicle_id if hasattr(source, 'plan') else source.vehicle_id
                if vehicle_id != data['vehicle'].pk:
                    raise ValidationError('Автомобіль витрати не збігається з джерелом.')
        if data.get('insurance_policy') and data['category'] != 'INSURANCE':
            raise ValidationError('Для полісу потрібна категорія INSURANCE.')
        if data.get('maintenance_record') and data['category'] != 'REPAIR':
            raise ValidationError('Для ТО потрібна категорія REPAIR.')
        return save_validated(Expense(**data, created_by=actor))
