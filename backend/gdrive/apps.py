from django.apps import AppConfig


class GdriveConfig(AppConfig):
    name = 'gdrive'
    label = 'gdrive'
    verbose_name = 'Google Drive'

    def ready(self):
        from . import checks  # noqa: F401  (registers the system checks)
