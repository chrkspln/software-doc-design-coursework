from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction, connection
from django.db.models import Q
from django.utils import timezone
from apps.drivers.models import Driver
from apps.fleet.models import Vehicle
from .models import Reminder, Notification
from .strategies import DueContext, DueStatus, DateDueStrategy, MileageDueStrategy

LABELS = {'DUE_SOON': 'Наближається строк', 'DUE': 'Настав строк', 'OVERDUE': 'Прострочено'}


class ReminderService:
    strategies = (DateDueStrategy(), MileageDueStrategy())

    @classmethod
    @transaction.atomic
    def check_all(cls, as_of=None):
        as_of = as_of or timezone.now()
        today = timezone.localdate(as_of)
        # One application-wide lock serializes scheduler and after-commit checks.
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_xact_lock(%s)', [73541027])
        manager_ids = list(User.objects.filter(is_active=True).filter(Q(is_superuser=True) | Q(groups__name='MANAGER')).values_list('id', flat=True).distinct())
        checked = []

        def update(source, obj, kind, label, date, validity=True, vehicle=None, driver=None):
            context = DueContext(today=today, due_date=date, is_valid_until=validity,
                odometer_km=vehicle.odometer_km if vehicle else None,
                due_odometer_km=obj.due_odometer_km if source == 'maintenance_plan' else None,
                warning_days=settings.REMINDER_WARNING_DAYS, warning_km=settings.REMINDER_WARNING_KM)
            status = max(strategy.evaluate(context) for strategy in cls.strategies)
            reminder, _ = Reminder.objects.get_or_create(**{source: obj, 'kind': kind}, defaults={'last_checked_at': as_of})
            active = status != DueStatus.OK
            if active and not reminder.is_active:
                reminder.episode_no += 1
            reminder.severity, reminder.is_active, reminder.last_checked_at = status.name, active, as_of
            reminder.save()
            checked.append(reminder.pk)
            recipients = set(manager_ids)
            if driver and driver.user_id and driver.is_active and driver.user.is_active and driver.user.groups.filter(name='DRIVER').exists():
                recipients.add(driver.user_id)
            if active:
                for recipient in recipients:
                    Notification.objects.get_or_create(reminder=reminder, recipient_id=recipient,
                        episode_no=reminder.episode_no, severity_snapshot=status.name,
                        defaults={'message': f'{LABELS[status.name]}: {label}'})

        for vehicle in Vehicle.objects.filter(archived_at__isnull=True):
            for plan in vehicle.maintenance_plans.filter(status='PLANNED'):
                update('maintenance_plan', plan, 'MAINTENANCE', f'{vehicle.registration_number} · {plan.title}', plan.due_date, False, vehicle=vehicle)
            policies = vehicle.insurance_policies.filter(valid_from__lte=today)
            policy = policies.filter(valid_until__gte=today).order_by('-valid_until', '-id').first() or policies.order_by('-valid_until', '-id').first()
            if policy:
                update('insurance_policy', policy, 'INSURANCE', f'{vehicle.registration_number} · страховка {policy.policy_number}', policy.valid_until)
            inspection = vehicle.technical_inspections.filter(inspected_on__lte=today).first()
            if inspection:
                update('technical_inspection', inspection, 'INSPECTION', f'{vehicle.registration_number} · технічна перевірка', inspection.valid_until)
        for driver in Driver.objects.filter(is_active=True).select_related('user'):
            if driver.license_number and driver.license_valid_until:
                update('driver', driver, 'LICENSE', f'{driver.full_name} · посвідчення', driver.license_valid_until, driver=driver)
            exam = driver.medical_exams.filter(examined_on__lte=today).first()
            if exam:
                update('medical_exam', exam, 'MEDICAL', f'{driver.full_name} · медогляд', exam.valid_until, driver=driver)
        Reminder.objects.exclude(pk__in=checked).update(is_active=False, severity='OK', last_checked_at=as_of)
        return Reminder.objects.filter(is_active=True).count()
