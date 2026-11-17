from django.conf import settings
from django.db import models
from apps.common.models import Timestamped


class Expense(Timestamped):
    vehicle = models.ForeignKey('fleet.Vehicle', on_delete=models.PROTECT, related_name='expenses')
    category = models.CharField(max_length=10, choices=[('FUEL', 'Паливо'), ('REPAIR', 'Ремонт / ТО'), ('INSURANCE', 'Страхування')])
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default='UAH', choices=[('UAH', 'UAH')])
    incurred_on = models.DateField()
    description = models.TextField(blank=True)
    trip = models.ForeignKey('trips.Trip', on_delete=models.PROTECT, null=True, blank=True, related_name='expenses')
    maintenance_record = models.OneToOneField('maintenance.MaintenanceRecord', on_delete=models.PROTECT, null=True, blank=True, related_name='expense')
    insurance_policy = models.OneToOneField('compliance.InsurancePolicy', on_delete=models.PROTECT, null=True, blank=True, related_name='expense')
    fuel_liters = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        ordering = ['-incurred_on', '-id']
        indexes = [models.Index(fields=['vehicle', 'incurred_on']), models.Index(fields=['category', 'incurred_on'])]
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0), name='expense_positive'),
            models.CheckConstraint(condition=models.Q(currency='UAH'), name='expense_uah'),
            models.CheckConstraint(condition=models.Q(fuel_liters__isnull=True) | models.Q(category='FUEL', fuel_liters__gt=0), name='expense_fuel_liters'),
            models.CheckConstraint(condition=(models.Q(trip__isnull=True, maintenance_record__isnull=True) | models.Q(trip__isnull=True, insurance_policy__isnull=True) | models.Q(maintenance_record__isnull=True, insurance_policy__isnull=True)), name='expense_one_source'),
        ]
