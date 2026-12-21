"""Public, email-free labels for members and their storage accounts.

API responses are reachable by anonymous readers, so they never carry email
addresses. Members appear by display name (falling back to username) and
connected Drives by "<name>'s Drive".
"""

from storage.models import StorageAccount


def member_label(user) -> str:
    if user is None:
        return 'Unknown member'
    profile = getattr(user, 'profile', None)
    if profile is not None and profile.display_name:
        return profile.display_name
    return user.get_full_name() or user.get_username()


def drive_label(connection) -> str:
    if connection is None:
        return 'Google Drive'
    return f"{member_label(connection.user)}'s Drive"


def account_label(account) -> str:
    """Safe display label for a storage account (never a Google email)."""
    if account is None:
        return ''
    if (
        account.provider == StorageAccount.GDRIVE
        and account.owner_id is not None
        and account.owner is not None
    ):
        return f"{member_label(account.owner)}'s Drive"
    return account.account_label
