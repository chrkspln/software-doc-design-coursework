from django.db import transaction


def save_validated(obj):
    obj.full_clean(validate_constraints=False)
    obj.save()
    return obj


def refresh_reminders():
    from apps.reminders.services import ReminderService
    transaction.on_commit(ReminderService.check_all, robust=True)
