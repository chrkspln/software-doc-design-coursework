from django.conf import settings
from django.db import models


class AuditEntry(models.Model):
    event_id = models.UUIDField(unique=True)
    event_name = models.CharField(max_length=60)
    entity_type = models.CharField(max_length=60)
    entity_id = models.PositiveBigIntegerField()
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    occurred_at = models.DateTimeField()
    details = models.JSONField(default=dict)

    class Meta:
        ordering = ['-occurred_at', '-id']
        indexes = [models.Index(fields=['entity_type', 'entity_id'])]
