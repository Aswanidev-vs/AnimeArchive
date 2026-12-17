"""Serializers for the API token management endpoints."""

from rest_framework import serializers

from api_access.models import ApiToken


class ApiTokenSerializer(serializers.ModelSerializer):
    id = serializers.SerializerMethodField()
    createdAt = serializers.DateTimeField(source='created_at', read_only=True)
    lastUsedAt = serializers.DateTimeField(
        source='last_used_at', allow_null=True, read_only=True
    )

    class Meta:
        model = ApiToken
        fields = ['id', 'name', 'prefix', 'createdAt', 'lastUsedAt']

    def get_id(self, obj):
        return str(obj.pk)


class ApiTokenCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)

    def validate_name(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError('Enter a token name.')
        return cleaned
