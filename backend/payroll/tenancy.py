from rest_framework.exceptions import PermissionDenied
from .models import Organization


def active_organization(request):
    user = request.user
    if not user or not user.is_authenticated:
        return None
    requested_id = request.headers.get('X-Organization-ID')
    if requested_id:
        try:
            organization = Organization.objects.filter(pk=int(requested_id)).first()
        except (TypeError, ValueError, OverflowError):
            organization = None
        from .organization_access import roles_for
        if not organization or not roles_for(user, organization):
            raise PermissionDenied('The selected organization is unavailable.')
        return organization
    organization = user.organization or user.organizations.first()
    if organization is None:
        membership = user.organization_memberships.filter(active=True).select_related('organization').order_by('organization_id').first()
        organization = membership.organization if membership else Organization.objects.filter(created_by=user).first()
    if organization:
        from .organization_access import roles_for
        if not roles_for(user, organization):
            raise PermissionDenied('Your membership in this organization is inactive.')
    return organization


def organization_for(request):
    organization = active_organization(request)
    if organization is None:
        raise PermissionDenied('An organization is required.')
    return organization
