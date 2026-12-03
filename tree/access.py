from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404

from .models import Family

LEVELS = {"view": Family.can_view, "edit": Family.can_edit, "manage": Family.can_manage}


def get_family(request, slug, need="view"):
    family = get_object_or_404(Family, slug=slug)
    if not LEVELS[need](family, request.user):
        if family.can_view(request.user):
            raise PermissionDenied("Недостаточно прав в этой семье")
        # Не раскрываем существование чужой семьи
        from django.http import Http404
        raise Http404
    request.family = family
    return family


def require_superuser(request):
    if not request.user.is_superuser:
        raise PermissionDenied("Только для администратора")
