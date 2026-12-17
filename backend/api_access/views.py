"""Personal API token management endpoints."""

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from api_access.authentication import ApiTokenChallengeAuthentication
from api_access.models import ApiToken
from api_access.serializers import ApiTokenCreateSerializer, ApiTokenSerializer


class ApiTokenListCreateView(APIView):
    """List the signed-in user's active tokens or issue a new one.

    Uses the project's default authentication classes (API token, then
    session) and explicitly requires authentication so the endpoints stay
    protected even when ``API_REQUIRE_AUTH`` is false.
    """

    authentication_classes = [ApiTokenChallengeAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        tokens = ApiToken.objects.filter(
            user=request.user, revoked_at__isnull=True
        ).order_by('-created_at', '-id')
        return Response(ApiTokenSerializer(tokens, many=True).data)

    def post(self, request):
        serializer = ApiTokenCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        token, raw = ApiToken.issue(request.user, serializer.validated_data['name'])
        data = dict(ApiTokenSerializer(token).data)
        # The raw token is returned exactly once, at creation time.
        data['token'] = raw
        return Response(data, status=status.HTTP_201_CREATED)


class ApiTokenDetailView(APIView):
    """Revoke one of the signed-in user's active tokens."""

    authentication_classes = [ApiTokenChallengeAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        token = get_object_or_404(
            ApiToken,
            pk=pk,
            user=request.user,
            revoked_at__isnull=True,
        )
        token.revoked_at = timezone.now()
        token.save(update_fields=['revoked_at'])
        return Response(status=status.HTTP_204_NO_CONTENT)
