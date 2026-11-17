from django.conf import settings
from django.db import models
from apps.common.models import Timestamped

SOURCES = ['maintenance_plan', 'insurance_policy', 'technical_inspection', 'medical_exam', 'driver']


class Reminder(Timestamped):
    kind = models.CharField(max_length=30)
    maintenance_plan = models.ForeignKey('maintenance.MaintenancePlan', on_delete=models.PROTECT, null=True, blank=True)
    insurance_policy = models.ForeignKey('compliance.InsurancePolicy', on_delete=models.PROTECT, null=True, blank=True)
    technical_inspection = models.ForeignKey('compliance.TechnicalInspection', on_delete=models.PROTECT, null=True, blank=True)
    medical_exam = models.ForeignKey('drivers.MedicalExam', on_delete=models.PROTECT, null=True, blank=True)
    driver = models.ForeignKey('drivers.Driver', on_delete=models.PROTECT, null=True, blank=True)
    severity = models.CharField(max_length=10, default='OK')
    is_active = models.BooleanField(default=False)
    episode_no = models.PositiveIntegerField(default=0)
    last_checked_at = models.DateTimeField()

    class Meta:
        ordering = ['-is_active', '-updated_at']
        constraints = [models.CheckConstraint(condition=models.Q(
            *[models.Q(**{s+'__isnull': s != active for s in SOURCES}) for active in SOURCES], _connector=models.Q.OR
        ), name='reminder_exactly_one_source')] + [
            models.UniqueConstraint(fields=[s, 'kind'], condition=models.Q(**{s+'__isnull': False}), name='reminder_unique_'+s) for s in SOURCES
        ]


class Notification(Timestamped):
    reminder = models.ForeignKey(Reminder, on_delete=models.PROTECT, related_name='notifications')
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='notifications')
    episode_no = models.PositiveIntegerField()
    severity_snapshot = models.CharField(max_length=10)
    message = models.TextField()
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [models.Index(fields=['recipient', 'read_at'])]
        constraints = [models.UniqueConstraint(fields=['reminder', 'recipient', 'episode_no', 'severity_snapshot'], name='notification_once')]
