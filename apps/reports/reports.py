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


class UtilizationReport(BaseReport):
    report_type = 'utilization'
    definition = ('Фактичні години рейсів / календарні години обліку × 100%. Ураховано ночі, вихідні та ТО. '
                  'Це зайнятість рейсами, включно із зупинками; показник не вимірює роботу двигуна чи продуктивність. '
                  'Загальний відсоток зважено за календарними годинами.')

    def load_data(self, params, as_of):
        vehicles = Vehicle.objects.all()
        if params.get('vehicle_id'):
            vehicles = vehicles.filter(pk=params['vehicle_id'])
        return vehicles.prefetch_related('trips')

    def calculate(self, data, params, as_of):
        rows, total_busy, total_calendar = [], 0.0, 0.0
        for vehicle in data:
            start = max(params['start'], vehicle.activated_at)
            end = min(params['end'], as_of, vehicle.archived_at or as_of)
            hours = max(0, (end-start).total_seconds()/3600)
            actual, planned = [], []
            for trip in vehicle.trips.all():
                if trip.status == 'COMPLETED':
                    actual.append((max(start, trip.actual_start_at), min(end, trip.actual_end_at)))
                elif trip.status == 'IN_PROGRESS':
                    actual.append((max(start, trip.actual_start_at), end))
                if trip.status == 'PLANNED':
                    planned.append((max(params['start'], vehicle.activated_at, trip.planned_start_at), min(params['end'], vehicle.archived_at or params['end'], trip.planned_end_at)))
            busy = union_hours(actual)
            total_busy += busy
            total_calendar += hours
            rows.append({'vehicle_id': vehicle.pk, 'vehicle': str(vehicle), 'busy_hours': round(busy, 4),
                'calendar_hours': round(hours, 4), 'utilization_percent': round(100*busy/hours, 2) if hours else None,
                'planned_hours': round(union_hours(planned), 4)})
        return {'rows': rows, 'totals': {'busy_hours': round(total_busy, 4), 'calendar_hours': round(total_calendar, 4),
            'utilization_percent': round(100*total_busy/total_calendar, 2) if total_calendar else None}}


class ExpenseReport(BaseReport):
    report_type = 'expenses'
    definition = 'Фактичні витрати в UAH за датою incurred_on. Поліс і ТО не додаються повторно. Страхування не розподіляється на місяці покриття.'

    def load_data(self, params, as_of):
        qs = Expense.objects.filter(incurred_on__range=(params['from'], params['to']))
        return qs.filter(vehicle_id=params['vehicle_id']) if params.get('vehicle_id') else qs

    def calculate(self, data, params, as_of):
        total = data.aggregate(total=Sum('amount'))['total'] or Decimal('0')
        rows = [{'vehicle_id': x['vehicle_id'], 'vehicle': x['vehicle__registration_number'], 'category': x['category'], 'amount': f"{x['amount']:.2f}", 'currency': 'UAH'}
                for x in data.order_by().values('vehicle_id', 'vehicle__registration_number', 'category').annotate(amount=Sum('amount')).order_by('vehicle_id','category')]
        monthly = {}
        for item in data:
            key = item.incurred_on.strftime('%Y-%m')
            monthly[key] = monthly.get(key, Decimal('0')) + item.amount
        return {'rows': rows, 'totals': {'amount': f'{total:.2f}', 'currency': 'UAH',
                'by_month': {k: f'{v:.2f}' for k,v in sorted(monthly.items())}}}


class UsageReport(BaseReport):
    report_type = 'usage'
    definition = ('Завершені рейси віднесено до періоду за фактичним поверненням. Пробіг і тривалість кожного такого рейсу '
                  'враховано повністю; відстань не ділиться між днями без проміжних вимірювань. Інші стани пораховано окремо за плановим виїздом.')

    def load_data(self, params, as_of):
        qs = Trip.objects.select_related('vehicle', 'driver')
        for key in ['vehicle_id', 'driver_id']:
            if params.get(key): qs = qs.filter(**{key: params[key]})
        completed = qs.filter(status='COMPLETED', actual_end_at__gte=params['start'], actual_end_at__lt=params['end'])
        other = dict(qs.filter(planned_start_at__gte=params['start'], planned_start_at__lt=params['end']).exclude(status='COMPLETED').values('status').annotate(n=Count('id')).values_list('status', 'n'))
        return completed, other

    def calculate(self, data, params, as_of):
        completed, other = data
        rows = [{'trip_id': trip.pk, 'vehicle': str(trip.vehicle), 'driver': trip.driver.full_name, 'distance_km': trip.distance_km,
                 'duration_hours': round((trip.actual_end_at-trip.actual_start_at).total_seconds()/3600, 4)} for trip in completed]
        distance = sum(r['distance_km'] for r in rows)
        groups = {}
        for field in ['vehicle', 'driver']:
            grouped = {}
            for row in rows:
                group = grouped.setdefault(row[field], {'name': row[field], 'trip_count': 0, 'distance_km': 0, 'duration_hours': 0})
                group['trip_count'] += 1
                group['distance_km'] += row['distance_km']
                group['duration_hours'] = round(group['duration_hours'] + row['duration_hours'], 4)
            groups['by_'+field] = list(grouped.values())
        return {'rows': rows, **groups, 'totals': {'completed_trip_count': len(rows), 'total_distance_km': distance,
            'total_completed_duration_hours': round(sum(r['duration_hours'] for r in rows),4),
            'average_distance_km': round(distance/len(rows),2) if rows else None, 'other_status_counts': other}}
