from django.core.management.base import BaseCommand
from apps.reminders.services import ReminderService


class Command(BaseCommand):
    help = 'Перерахувати внутрішні нагадування.'

    def handle(self, *args, **options):
        count = ReminderService.check_all()
        self.stdout.write(self.style.SUCCESS(f'Активних нагадувань: {count}'))
