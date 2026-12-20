"""Model permissions for the archive members' Django admin access.

Staff accounts (haruki, miyu) sign in to `/admin/` to manage the archive; the
admin checks model permissions before it lists anything, and without them the
index looks empty. Members get full access to the archive, storage and
API-token models, and view-only access to the Drive bookkeeping models (whose
admin is read-only anyway).
"""

from django.contrib.auth.management import create_permissions
from django.contrib.auth.models import Group, Permission, User
from django.db.models import Q

MEMBER_GROUP_NAME = 'Archive members'
FULL_ACCESS_APPS = ('archive', 'storage', 'api_access')
VIEW_ONLY_APPS = ('gdrive',)
_MANAGED_APPS = FULL_ACCESS_APPS + VIEW_ONLY_APPS


def _ensure_permissions(using):
    """Permissions are created by post_migrate, which can run after the archive
    signal on a fresh database — make sure they exist before the group is set."""
    from django.apps import apps as global_apps

    for app_config in global_apps.get_app_configs():
        if app_config.name in _MANAGED_APPS:
            create_permissions(app_config, verbosity=0, using=using)


def _member_permissions():
    return Permission.objects.filter(
        Q(content_type__app_label__in=FULL_ACCESS_APPS)
        | Q(content_type__app_label__in=VIEW_ONLY_APPS, codename__startswith='view_')
    )


def ensure_member_admin_group(using='default'):
    """Create/refresh the members group and add every staff member profile.

    Idempotent: safe to call from post_migrate, seed_archive and tests. Only
    staff accounts that carry an archive Profile join the group; superusers
    and staff without a Profile are left alone.
    """
    _ensure_permissions(using)
    group, _ = Group.objects.get_or_create(name=MEMBER_GROUP_NAME)
    group.permissions.set(_member_permissions())
    members = (
        User.objects.filter(is_staff=True, is_superuser=False, profile__isnull=False)
        .exclude(groups=group)
    )
    for user in members:
        user.groups.add(group)
    return group
