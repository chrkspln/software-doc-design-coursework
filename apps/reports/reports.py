from abc import ABC, abstractmethod
from datetime import datetime, time, timedelta, timezone as dt_timezone
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db.models import Sum, Count
from django.utils import timezone
from apps.fleet.models import Vehicle
from apps.trips.models import Trip
from apps.expenses.models import Expense


def union_hours(intervals):
    total = 0.0
    end = None
    for start, finish in sorted(intervals):
        if finish <= start:
            continue
        if end is None or start >= end:
            total += (finish-start).total_seconds()
        elif finish > end:
            total += (finish-end).total_seconds()
        end = max(end, finish) if end else finish
    return total / 3600


class BaseReport(ABC):
    report_type = ''
    definition = ''

    def generate(self, filters, as_of=None):
        as_of = as_of or timezone.now()
        params = self.validate_filters(filters)
        data = self.load_data(params, as_of)
        metrics = self.calculate(data, params, as_of)
        return self.format_result(metrics, params, as_of)

    def validate_filters(self, filters):
        try:
            start_date = datetime.strptime(filters['from'], '%Y-%m-%d').date()
            end_date = datetime.strptime(filters['to'], '%Y-%m-%d').date()
            if start_date > end_date or (end_date-start_date).days > 3660:
                raise ValueError
            zone = timezone.get_default_timezone()
            params = {'from': start_date, 'to': end_date,
                'start': datetime.combine(start_date, time.min, zone).astimezone(dt_timezone.utc),
                'end': datetime.combine(end_date+timedelta(days=1), time.min, zone).astimezone(dt_timezone.utc)}
            for key in ['vehicle_id', 'driver_id']:
                if filters.get(key):
                    params[key] = int(filters[key])
                    if params[key] <= 0: raise ValueError
            if 'driver_id' in params and self.report_type != 'usage':
                raise ValidationError('Фільтр водія доступний лише у звіті використання.')
            return params
        except (KeyError, ValueError, TypeError, OverflowError):
            raise ValidationError('Вкажіть коректні дати from/to (YYYY-MM-DD), період до 10 років та числові ID.')

    @abstractmethod
    def load_data(self, params, as_of):
        pass

    @abstractmethod
    def calculate(self, data, params, as_of):
        pass

    def format_result(self, metrics, params, as_of):
        return {'type': self.report_type, 'filters': {k: str(v) for k,v in params.items() if k not in ['start', 'end']},
                'as_of': as_of, 'definition': self.definition, 'columns': list(metrics['rows'][0]) if metrics['rows'] else [], **metrics}
