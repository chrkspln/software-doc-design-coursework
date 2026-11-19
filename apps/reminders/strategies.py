from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from enum import IntEnum


class DueStatus(IntEnum):
    OK = 0
    DUE_SOON = 1
    DUE = 2
    OVERDUE = 3


@dataclass
class DueContext:
    today: date
    due_date: date | None = None
    is_valid_until: bool = False
    odometer_km: int | None = None
    due_odometer_km: int | None = None
    warning_days: int = 7
    warning_km: int = 500


class DueStrategy(ABC):
    @abstractmethod
    def evaluate(self, context: DueContext) -> DueStatus:
        pass


class DateDueStrategy(DueStrategy):
    def evaluate(self, context):
        if context.due_date is None:
            return DueStatus.OK
        remaining = (context.due_date - context.today).days
        if remaining < 0:
            return DueStatus.OVERDUE
        if remaining == 0 and not context.is_valid_until:
            return DueStatus.DUE
        return DueStatus.DUE_SOON if remaining <= context.warning_days else DueStatus.OK


class MileageDueStrategy(DueStrategy):
    def evaluate(self, context):
        if context.due_odometer_km is None or context.odometer_km is None:
            return DueStatus.OK
        remaining = context.due_odometer_km - context.odometer_km
        if remaining < 0:
            return DueStatus.OVERDUE
        if remaining == 0:
            return DueStatus.DUE
        return DueStatus.DUE_SOON if remaining <= context.warning_km else DueStatus.OK
