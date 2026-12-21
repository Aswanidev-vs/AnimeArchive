"""Shared DRF permission sets for the archive API.

The global default (`IsAuthenticatedOrReadOnly`, or `IsAuthenticated` when
`API_REQUIRE_AUTH=true`) makes every read public and every write member-only.
Staff-only surfaces (the admin console and the archive-wide destructive
actions) layer `STAFF_PERMISSIONS` on top.
"""

from rest_framework.permissions import IsAdminUser, IsAuthenticated

STAFF_PERMISSIONS = [IsAuthenticated, IsAdminUser]
