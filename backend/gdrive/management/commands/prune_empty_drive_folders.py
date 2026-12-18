"""Delete empty series and collection-cover folders from members' Drives."""

from django.core.management.base import BaseCommand

from gdrive import services
from gdrive.models import GoogleDriveConnection


class Command(BaseCommand):
    help = (
        'Delete empty ScreenshotLibrary subfolders left behind by deleted '
        'cuts or collection covers.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run', action='store_true',
            help='Report what would be removed without deleting anything.',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        removed_total = 0
        failures = 0
        connections = GoogleDriveConnection.objects.filter(
            is_connected=True, reauth_required=False
        ).select_related('user')

        for connection in connections:
            label = connection.google_email or connection.google_account_id
            try:
                removed = services.prune_empty_series_folders(
                    connection, dry_run=dry_run
                )
            except Exception as exc:
                failures += 1
                self.stderr.write(self.style.WARNING(
                    f'{label}: skipped ({exc})'
                ))
                continue
            removed_total += len(removed)
            action = 'Would remove' if dry_run else 'Removed'
            for name in removed:
                self.stdout.write(f'{label}: {action} {name}')

        prefix = 'Dry run: would remove' if dry_run else 'Removed'
        self.stdout.write(self.style.SUCCESS(
            f'{prefix} {removed_total} empty folder(s).'
        ))
        if failures:
            self.stderr.write(self.style.WARNING(
                f'{failures} Drive connection(s) could not be checked.'
            ))
