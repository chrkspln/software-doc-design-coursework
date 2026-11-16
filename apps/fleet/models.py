from django.core.validators import RegexValidator, MinValueValidator, MaxValueValidator
from django.db import models
from apps.common.models import Timestamped


class Vehicle(Timestamped):
    class Condition(models.TextChoices):
        SERVICEABLE = 'SERVICEABLE', 'Справний'
        NEEDS_REPAIR = 'NEEDS_REPAIR', 'Потребує ремонту'
        IN_MAINTENANCE = 'IN_MAINTENANCE', 'На ТО'

    vin = models.CharField(max_length=17, unique=True, validators=[RegexValidator(r'^[A-HJ-NPR-Z0-9]{17}$', 'VIN має містити 17 допустимих символів.')])
    registration_number = models.CharField(max_length=20, unique=True)
    make = models.CharField(max_length=80)
    model = models.CharField(max_length=80)
    manufacture_year = models.PositiveIntegerField(validators=[MinValueValidator(1900), MaxValueValidator(2100)])
    technical_condition = models.CharField(max_length=20, choices=Condition.choices, default=Condition.SERVICEABLE)
    required_license_category = models.CharField(max_length=4, default='B')
    odometer_km = models.PositiveIntegerField(default=0)
    activated_at = models.DateTimeField()
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['registration_number']
        constraints = [models.CheckConstraint(condition=models.Q(archived_at__isnull=True) | models.Q(archived_at__gte=models.F('activated_at')), name='vehicle_active_dates')]

    def __str__(self):
        return f'{self.registration_number} · {self.make} {self.model}'
