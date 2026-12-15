"""Access control for the shared Drive gallery.

Membership — not merely being connected to Drive — gates gallery reads and
uploads, because several users' Drive accounts contribute files to one
gallery: a connected user who never joined the gallery must not see (or add
to) other members' screenshots.
"""

from rest_framework.permissions import BasePermission

from .exceptions import PermissionDenied
from .models import Gallery, GalleryMember


def _shared_gallery():
    return Gallery.get_shared()


def _is_gallery_member(user) -> bool:
    if user is None or not getattr(user, 'is_authenticated', False):
        return False
    shared = _shared_gallery()
    return GalleryMember.objects.filter(gallery=shared, user=user).exists()


class IsGalleryMember(BasePermission):
    """Allow only authenticated members of the shared gallery."""

    message = 'Gallery membership required.'

    def has_permission(self, request, view):
        user = getattr(request, 'user', None)
        if user is None or not getattr(user, 'is_authenticated', False):
            return False
        if not _is_gallery_member(user):
            # Raise instead of returning False so the response uses the
            # API's {code, message} shape, not DRF's default detail body.
            raise PermissionDenied(self.message)
        return True


# Alternate spelling used by callers written against the endpoint spec.
IsAuthenticatedGalleryMember = IsGalleryMember


def require_gallery_member(user):
    """Return the membership for `user`, raising ``PermissionDenied`` if absent."""
    if not _is_gallery_member(user):
        raise PermissionDenied('Gallery membership required.')
    shared = _shared_gallery()
    return GalleryMember.objects.filter(gallery=shared, user=user).first()
