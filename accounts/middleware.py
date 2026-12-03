from django.conf import settings
from django.shortcuts import redirect
from django.urls import reverse

OPEN_PREFIXES = ("/accounts/login", "/invite/", "/static/", "/favicon", "/robots.txt", "/healthz")


class LoginRequiredMiddleware:
    """Сайт закрытый: всё, кроме входа и приглашений, требует авторизации."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        if not request.user.is_authenticated and not path.startswith(OPEN_PREFIXES):
            if path.startswith("/admin/"):
                return redirect(f"{reverse(settings.LOGIN_URL)}?next={path}")
            return redirect(f"{reverse(settings.LOGIN_URL)}?next={request.get_full_path()}")
        return self.get_response(request)
