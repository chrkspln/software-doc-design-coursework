from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from django.utils import timezone


@dataclass(frozen=True)
class DomainEvent:
    name: str
    entity_type: str
    entity_id: int
    actor_id: int | None = None
    details: dict = field(default_factory=dict)
    event_id: UUID = field(default_factory=uuid4)
    occurred_at: datetime = field(default_factory=timezone.now)


class EventObserver(ABC):
    @abstractmethod
    def update(self, event):
        pass


class EventPublisher:
    def __init__(self):
        self.observers = []

    def attach(self, observer):
        if observer not in self.observers:
            self.observers.append(observer)

    def detach(self, observer):
        self.observers.remove(observer)

    def notify(self, event):
        for observer in tuple(self.observers):
            observer.update(event)
