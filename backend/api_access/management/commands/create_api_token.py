"""Issue a personal API token from the command line.

The raw token is printed once to stdout and never logged or stored.
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from api_access.models import ApiToken


class Command(BaseCommand):
    help = 'Create a personal API token for a user and print the raw token once.'

    def add_arguments(self, parser):
        parser.add_argument('--user', required=True, help='Username that owns the token.')
        parser.add_argument('--name', required=True, help='Label for the token.')

    def handle(self, *args, **options):
        username = (options.get('user') or '').strip()
        name = (options.get('name') or '').strip()
        if not username:
            raise CommandError('A username is required.')
        if not name:
            raise CommandError('A token name is required.')

        User = get_user_model()
        try:
            user = User.objects.get(username=username)
        except User.DoesNotExist:
            raise CommandError(f'Unknown user: {username}')

        try:
            token, raw = ApiToken.issue(user, name)
        except ValueError as exc:
            raise CommandError(str(exc))

        self.stdout.write(f'User: {user.username}')
        self.stdout.write(f'Name: {token.name}')
        self.stdout.write(f'Prefix: {token.prefix}')
        self.stdout.write(f'Token: {raw}')
        self.stdout.write('Store this token now; it will not be shown again.')
