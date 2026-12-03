from django.conf import settings


def theme(request):
    codes = {c for c, _ in settings.THEMES}
    current = request.COOKIES.get("theme")
    if current not in codes:
        user = getattr(request, "user", None)
        current = user.get_theme() if user and user.is_authenticated else settings.DEFAULT_THEME
    return {"theme": current, "themes": settings.THEMES}
