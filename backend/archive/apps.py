from django.apps import AppConfig
from django.db.models.signals import post_migrate


def ensure_member_admin_access(sender, using='default', **kwargs):
    from archive.member_access import ensure_member_admin_group

    ensure_member_admin_group(using=using)


class ArchiveConfig(AppConfig):
    name = 'archive'

    def ready(self):
        # Every migrate run refreshes the members' admin group, so existing
        # databases pick up the permissions without a data migration.
        post_migrate.connect(
            ensure_member_admin_access,
            sender=self,
            dispatch_uid='archive.ensure_member_admin_access',
        )
