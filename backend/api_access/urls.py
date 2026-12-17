"""URL routes for personal API tokens and the hosted MCP endpoint."""

from django.urls import path

from api_access.mcp import McpView
from api_access.views import ApiTokenDetailView, ApiTokenListCreateView

app_name = 'api_access'

urlpatterns = [
    path('auth/api-tokens/', ApiTokenListCreateView.as_view(), name='api-token-list'),
    path('auth/api-tokens/<int:pk>/', ApiTokenDetailView.as_view(), name='api-token-detail'),
    path('mcp/', McpView.as_view(), name='mcp'),
]
