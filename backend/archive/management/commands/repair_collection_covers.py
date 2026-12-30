"""Repair collection covers whose Drive file id no longer has an available
``Screenshot`` row.

For each collection that still points at a ``cover_drive_file_id``:

* if an available ``Screenshot`` row exists, the cover is fine (skip);
* otherwise try to re-link the file via every member Drive connection. If the
  file still exists in Drive, re-create the missing ``Screenshot`` row so the
  signed preview URL works again;
* if the file is gone (or no connection can reach it), clear the dangling
  ``cover_drive_file_id`` so the card falls back instead of showing a broken
  image.

Run after reconnecting any Drive account whose token died, e.g.::

    python manage.py repair_collection_covers
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from archive.models import Collection
from gdrive import services as drive_services
from gdrive.models import GoogleDriveConnection, Screenshot


class Command(BaseCommand):
    help = 'Repair collection covers with dangling Drive file ids.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run', action='store_true',
            help='Report what would change without writing.',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        repaired = 0
        cleared = 0
        ok = 0
        connections = list(
            GoogleDriveConnection.objects.filter(is_connected=True)
            .select_related('user')
            .order_by('pk')
        )

        for collection in Collection.objects.exclude(cover_drive_file_id=''):
            fid = collection.cover_drive_file_id
            if Screenshot.objects.filter(
                google_file_id=fid, status=Screenshot.AVAILABLE
            ).exists():
                ok += 1
                continue

            # Try to re-link the file through any connected account.
            relinked = False
            for connection in connections:
                try:
                    service = drive_services.get_drive_service(connection)
                except Exception as exc:  # noqa: BLE001
                    self.stderr.write(
                        f'  {connection.user.username}: cannot get Drive service '
                        f'({exc})'
                    )
                    continue
                try:
                    meta = service.files().get(
                        fileId=fid,
                        fields='id,name,mimeType,size,createdTime,thumbnailLink,'
                               'description',
                    ).execute()
                except Exception as exc:  # noqa: BLE001
                    status_code = getattr(exc, 'status_code', None)
                    if status_code is None:
                        resp = getattr(exc, 'resp', None)
                        status_code = getattr(resp, 'status', None)
                    if status_code == 404:
                        continue
                    self.stderr.write(
                        f'  {connection.user.username}: Drive error for '
                        f'{fid}: {exc}'
                    )
                    continue

                if not isinstance(meta, dict) or not meta.get('id'):
                    continue

                # Re-create the missing Screenshot row, or flip an existing
                # unavailable row (e.g. marked missing by a sync) back.
                if dry_run:
                    self.stdout.write(
                        f'  would re-link {fid} via {connection.user.username} '
                        f'for collection {collection.pk} ({collection.name!r})'
                    )
                    relinked = True
                    break

                with transaction.atomic():
                    shot, _created = Screenshot.objects.update_or_create(
                        connection=connection,
                        google_file_id=meta['id'],
                        defaults={
                            'uploaded_by': connection.user,
                            'filename': meta.get('name', '') or '',
                            'mime_type': meta.get('mimeType', '') or '',
                            'file_size': drive_services._int_or_none(meta.get('size')),
                            'thumbnail_url': meta.get('thumbnailLink', '') or '',
                            'drive_created_at': drive_services._parse_drive_time(
                                meta.get('createdTime')
                            ),
                            'description': meta.get('description', '') or '',
                            'status': Screenshot.AVAILABLE,
                        },
                    )
                relinked = True
                repaired += 1
                self.stdout.write(
                    f'  re-linked {fid} via {connection.user.username} '
                    f'for collection {collection.pk} ({collection.name!r})'
                )
                break

            if relinked:
                continue

            # File is gone (or unreachable): clear the dangling reference.
            if dry_run:
                self.stdout.write(
                    f'  would clear dangling cover_drive_file_id={fid} '
                    f'for collection {collection.pk} ({collection.name!r})'
                )
            else:
                Collection.objects.filter(pk=collection.pk).update(
                    cover_drive_file_id=''
                )
                cleared += 1
                self.stdout.write(
                    f'  cleared dangling cover_drive_file_id={fid} '
                    f'for collection {collection.pk} ({collection.name!r})'
                )

        self.stdout.write('')
        self.stdout.write(
            f'OK: {ok} already healthy, {repaired} re-linked, '
            f'{cleared} cleared.'
        )
        if dry_run:
            self.stdout.write('(dry run: no changes written)')

