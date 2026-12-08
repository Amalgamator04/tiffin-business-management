from django.contrib.staticfiles.management.commands.runserver import Command as DjangoRunserverCommand
from django.db.utils import OperationalError


class Command(DjangoRunserverCommand):
    def check_migrations(self):
        try:
            super().check_migrations()
        except OperationalError as error:
            self.stderr.write(self.style.ERROR(f'Database connection check failed: {error}'))
            self.stderr.write(
                'Starting Django anyway; /api/health/ will report database availability.'
            )
