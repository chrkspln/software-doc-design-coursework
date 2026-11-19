from django.db import transaction
from apps.common.services import save_validated, refresh_reminders
from apps.expenses.services import ExpenseService
from apps.fleet.models import Vehicle
from .models import InsurancePolicy, TechnicalInspection


class ComplianceService:
    @staticmethod
    @transaction.atomic
    def add_policy(data, actor, amount=None):
        Vehicle.objects.select_for_update().get(pk=data['vehicle'].pk)
        obj = save_validated(InsurancePolicy(**data, created_by=actor))
        if amount is not None:
            ExpenseService.record({'vehicle': obj.vehicle, 'category': 'INSURANCE', 'amount': amount,
                                   'incurred_on': obj.valid_from, 'insurance_policy': obj, 'description': obj.policy_number}, actor)
        refresh_reminders()
        return obj

    @staticmethod
    @transaction.atomic
    def add_inspection(data):
        Vehicle.objects.select_for_update().get(pk=data['vehicle'].pk)
        obj = save_validated(TechnicalInspection(**data))
        refresh_reminders()
        return obj
