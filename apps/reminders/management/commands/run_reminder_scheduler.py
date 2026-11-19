import logging
import signal
from threading import Event
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from apps.reminders.services import ReminderService

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = 'Перевіряти нагадування при запуску та з заданим інтервалом.'

    def handle(self, *args, **options):
        stopped = Event()
        for sig in [signal.SIGTERM, signal.SIGINT]:
            signal.signal(sig, lambda *_: stopped.set())
        while not stopped.is_set():
            try:
                close_old_connections()
                count = ReminderService.check_all()
                self.stdout.write(f'Перевірено; активних нагадувань: {count}')
            except Exception:
                logger.exception('Помилка перевірки нагадувань. Наступну спробу буде виконано автоматично.')
            stopped.wait(settings.REMINDER_CHECK_SECONDS)
