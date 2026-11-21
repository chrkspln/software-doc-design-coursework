from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Створити ролі без зміни існуючих користувачів.'

    def handle(self, *args, **options):
        for name in ['MANAGER', 'DRIVER']:
            Group.objects.get_or_create(name=name)
        self.stdout.write(self.style.SUCCESS('Ролі створено.'))
