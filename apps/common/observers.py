from django.db import transaction

from .events import EventObserver, EventPublisher, DomainEvent


class AuditLogObserver(EventObserver):
    def update(self, event):
        from apps.audit.models import AuditEntry
        AuditEntry.objects.get_or_create(event_id=event.event_id, defaults={
            'event_name': event.name, 'entity_type': event.entity_type,
            'entity_id': event.entity_id, 'actor_id': event.actor_id,
            'occurred_at': event.occurred_at, 'details': event.details,
        })


class ReminderRefreshObserver(EventObserver):
    def update(self, event):
        from apps.reminders.services import ReminderService
        transaction.on_commit(ReminderService.check_all, robust=True)


publisher = EventPublisher()
publisher.attach(AuditLogObserver())
publisher.attach(ReminderRefreshObserver())


def publish_change(name, obj, actor=None, **details):
    event = DomainEvent(name, obj._meta.label_lower, obj.pk,
                        actor_id=actor.pk if actor else None, details=details)
    publisher.notify(event)
