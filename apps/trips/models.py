from django.conf import settings
from django.db import models
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeOperators
from apps.common.models import Timestamped


class Trip(Timestamped):
    class Status(models.TextChoices):
        PLANNED = 'PLANNED', 'Заплановано'
        IN_PROGRESS = 'IN_PROGRESS', 'У рейсі'
        COMPLETED = 'COMPLETED', 'Завершено'
        CANCELLED = 'CANCELLED', 'Скасовано'

    vehicle = models.ForeignKey('fleet.Vehicle', on_delete=models.PROTECT, related_name='trips')
    driver = models.ForeignKey('drivers.Driver', on_delete=models.PROTECT, related_name='trips')
    route_origin = models.CharField(max_length=150)
    route_destination = models.CharField(max_length=150)
    route_description = models.TextField(blank=True)
    planned_start_at = models.DateTimeField()
    planned_end_at = models.DateTimeField()
    actual_start_at = models.DateTimeField(null=True, blank=True)
    actual_end_at = models.DateTimeField(null=True, blank=True)
    start_odometer_km = models.PositiveIntegerField(null=True, blank=True)
    end_odometer_km = models.PositiveIntegerField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PLANNED)
    cancellation_reason = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        ordering = ['-planned_start_at', '-id']
        indexes = [models.Index(fields=['vehicle', 'planned_start_at']), models.Index(fields=['driver', 'planned_start_at']), models.Index(fields=['status', 'actual_end_at'])]
        constraints = [
            models.CheckConstraint(condition=models.Q(planned_end_at__gt=models.F('planned_start_at')), name='trip_planned_dates'),
            models.CheckConstraint(condition=(
                models.Q(status__in=['PLANNED', 'CANCELLED'], actual_start_at__isnull=True, actual_end_at__isnull=True, start_odometer_km__isnull=True, end_odometer_km__isnull=True) |
                models.Q(status='IN_PROGRESS', actual_start_at__isnull=False, start_odometer_km__isnull=False, actual_end_at__isnull=True, end_odometer_km__isnull=True) |
                models.Q(status='COMPLETED', actual_start_at__isnull=False, actual_end_at__isnull=False, start_odometer_km__isnull=False, end_odometer_km__isnull=False, actual_end_at__gt=models.F('actual_start_at'), end_odometer_km__gte=models.F('start_odometer_km'))
            ), name='trip_state_fields'),
            models.CheckConstraint(condition=~models.Q(status='CANCELLED') | ~models.Q(cancellation_reason=''), name='trip_cancel_reason'),
        ] + [
            models.UniqueConstraint(fields=[field], condition=models.Q(status='IN_PROGRESS'), name=f'one_active_trip_{field}') for field in ['vehicle', 'driver']
        ] + [
            ExclusionConstraint(name=f'trip_no_overlap_{field}', expressions=[
                (field, RangeOperators.EQUAL),
                (models.Func('planned_start_at', 'planned_end_at', models.Value('[)'), function='TSTZRANGE', output_field=DateTimeRangeField()), RangeOperators.OVERLAPS),
            ], condition=models.Q(status__in=['PLANNED', 'IN_PROGRESS'])) for field in ['vehicle', 'driver']
        ]

    @property
    def distance_km(self):
        if self.status == self.Status.COMPLETED:
            return self.end_odometer_km - self.start_odometer_km
        return None
