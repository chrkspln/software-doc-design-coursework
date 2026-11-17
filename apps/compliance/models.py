from django.conf import settings
from django.db import models
from apps.common.models import Timestamped


class InsurancePolicy(Timestamped):
    vehicle = models.ForeignKey('fleet.Vehicle', on_delete=models.PROTECT, related_name='insurance_policies')
    policy_number = models.CharField(max_length=80)
    insurer = models.CharField(max_length=150)
    valid_from = models.DateField()
    valid_until = models.DateField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        ordering = ['-valid_from', '-id']
        constraints = [models.CheckConstraint(condition=models.Q(valid_until__gte=models.F('valid_from')), name='insurance_policy_dates')]


class TechnicalInspection(Timestamped):
    vehicle = models.ForeignKey('fleet.Vehicle', on_delete=models.PROTECT, related_name='technical_inspections')
    inspected_on = models.DateField()
    valid_until = models.DateField()
    result = models.CharField(max_length=6, choices=[('PASSED', 'Успішно'), ('FAILED', 'Не пройдено')])
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-inspected_on', '-id']
        constraints = [models.CheckConstraint(condition=models.Q(valid_until__gte=models.F('inspected_on')), name='inspection_dates')]
