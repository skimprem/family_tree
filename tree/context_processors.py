from .models import Comment, Family, Membership


def families(request):
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    match = getattr(request, "resolver_match", None)
    slug = match.kwargs.get("slug") if match else None
    current = getattr(request, "family", None)
    if current is None and slug:
        current = Family.objects.filter(slug=slug).first()
        if current and not current.can_view(user):
            current = None
    ctx = {"my_families": Family.objects.all() if user.is_superuser else user.families.all()}
    if current:
        ctx["family"] = current
        ctx["family_role"] = current.role_of(user)
        ctx["family_role_label"] = "администратор" if user.is_superuser else {
            "viewer": "зритель", "operator": "редактор", "owner": "владелец"}.get(ctx["family_role"], "")
        me = Membership.objects.filter(family=current, user=user).select_related("person").first()
        ctx["my_person"] = me.person if me else None   # «Это я» в этой семье
        ctx["can_edit"] = current.can_edit(user)
        ctx["can_manage"] = current.can_manage(user)
        if ctx["can_edit"]:
            ctx["open_notes"] = Comment.objects.filter(family=current, is_note=True, resolved=False).count()
    return ctx
