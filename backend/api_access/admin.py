"""Admin surface for API tokens.

Raw tokens never exist in the database, so only metadata is shown and nothing
credential-like is editable.
"""

from django.contrib import admin

from api_access.models import ApiToken


@admin.register(ApiToken)
class ApiTokenAdmin(admin.ModelAdmin):
    list_display = ['name', 'user', 'prefix', 'created_at', 'last_used_at', 'revoked_at']
    list_filter = ['revoked_at']
    search_fields = ['name', 'prefix', 'user__username']
    list_select_related = ['user']
    readonly_fields = [
        'user', 'name', 'prefix', 'token_hash', 'created_at', 'last_used_at', 'revoked_at',
    ]
    fields = [
        'user', 'name', 'prefix', 'token_hash', 'created_at', 'last_used_at', 'revoked_at',
    ]

    def has_add_permission(self, request):
        # Tokens are issued from the API or the create_api_token command so
        # the raw value can be shown exactly once.
        return False
