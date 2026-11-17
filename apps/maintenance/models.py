from django.conf import settings
from django.db import models
from django.core.validators import MinValueValidator
from apps.common.models import Timestamped
from apps.fleet.models import Vehicle


class MaintenancePlan(Timestamped):
    vehicle = models.ForeignKey(Vehicle, on_delete=models.PROTECT, related_name='maintenance_plans')
    title = models.CharField(max_length=150)
    due_date = models.DateField(null=True, blank=True)
    due_odometer_km = models.PositiveIntegerField(null=True, blank=True)
    repeat_days = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(1)])
    repeat_km = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(1)])
    status = models.CharField(max_length=12, default='PLANNED', choices=[('PLANNED', 'Заплановано'), ('IN_PROGRESS', 'Виконується'), ('COMPLETED', 'Завершено'), ('CANCELLED', 'Скасовано')])
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['due_date', 'id']
        constraints = [
            models.CheckConstraint(condition=models.Q(due_date__isnull=False) | models.Q(due_odometer_km__isnull=False), name='maintenance_has_threshold'),
            models.CheckConstraint(condition=models.Q(repeat_days__isnull=True) | models.Q(repeat_days__gt=0), name='maintenance_repeat_days'),
            models.CheckConstraint(condition=models.Q(repeat_km__isnull=True) | models.Q(repeat_km__gt=0), name='maintenance_repeat_km'),
            models.UniqueConstraint(fields=['vehicle'], condition=models.Q(status='IN_PROGRESS'), name='one_active_maintenance'),
        ]


class MaintenanceRecord(Timestamped):
    plan = models.OneToOneField(MaintenancePlan, on_delete=models.PROTECT, related_name='record')
    performed_at = models.DateTimeField()
    odometer_km = models.PositiveIntegerField()
    work_description = models.TextField()
    result_condition = models.CharField(max_length=20, choices=[(Vehicle.Condition.SERVICEABLE, 'Справний'), (Vehicle.Condition.NEEDS_REPAIR, 'Потребує ремонту')])
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
