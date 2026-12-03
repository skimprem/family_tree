from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.core.cache import cache
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import CodeForm, LoginForm, ProfileForm
from .twofactor import factor_for

PENDING_KEY = "2fa_pending_user"


def _safe_next(request):
    nxt = request.POST.get("next") or request.GET.get("next") or ""
    if url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return nxt
    return settings.LOGIN_REDIRECT_URL


def _fail_key(username):
    return f"login-fail:{username.lower()}"


def login_view(request):
    if request.user.is_authenticated:
        return redirect(_safe_next(request))
    form = LoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        username = form.cleaned_data["username"].strip()
        fails = cache.get(_fail_key(username), 0)
        if fails >= settings.LOGIN_FAILURE_LIMIT:
            form.add_error(None, "Слишком много неудачных попыток. Попробуйте через 15 минут.")
        else:
            user = authenticate(request, username=username, password=form.cleaned_data["password"])
            if user is None:
                cache.set(_fail_key(username), fails + 1, settings.LOGIN_LOCKOUT_SECONDS)
                form.add_error(None, "Неверный логин или пароль")
            else:
                cache.delete(_fail_key(username))
                factor = factor_for(user)
                if factor:
                    # Шаг 2: пароль верный, ждём код второго фактора
                    request.session[PENDING_KEY] = user.pk
                    request.session["2fa_next"] = _safe_next(request)
                    factor.send(request)
                    return redirect("login_verify")
                login(request, user)
                return redirect(_safe_next(request))
    return render(request, "accounts/login.html", {"form": form, "next": request.GET.get("next", "")})


def login_verify(request):
    User = get_user_model()
    user = User.objects.filter(pk=request.session.get(PENDING_KEY), is_active=True).first()
    factor = factor_for(user) if user else None
    if not factor:
        request.session.pop(PENDING_KEY, None)
        return redirect("login")
    form = CodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if factor.verify(request, form.cleaned_data["code"].strip()):
            nxt = request.session.pop("2fa_next", settings.LOGIN_REDIRECT_URL)
            request.session.pop(PENDING_KEY, None)
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            return redirect(nxt)
        form.add_error("code", "Неверный код")
    return render(request, "accounts/verify.html", {"form": form, "factor": factor})


@require_POST
def logout_view(request):
    logout(request)
    return redirect(settings.LOGOUT_REDIRECT_URL)


def profile(request):
    form = ProfileForm(request.POST or None, instance=request.user, prefix="p")
    pform = PasswordChangeForm(request.user, request.POST or None, prefix="pw")
    if request.method == "POST":
        if "save_profile" in request.POST and form.is_valid():
            form.save()
            messages.success(request, "Профиль сохранён")
            resp = redirect("profile")
            if request.user.theme:
                resp.set_cookie("theme", request.user.theme, max_age=3600 * 24 * 365, samesite="Lax")
            return resp
        if "change_password" in request.POST and pform.is_valid():
            pform.save()
            update_session_auth_hash(request, pform.user)
            messages.success(request, "Пароль изменён")
            return redirect("profile")
    memberships = request.user.memberships.select_related("family", "person__family").order_by("family__name")
    return render(request, "accounts/profile.html", {"form": form, "pform": pform, "memberships": memberships})


@require_POST
def set_theme(request):
    codes = {c for c, _ in settings.THEMES}
    theme = request.POST.get("theme")
    resp = redirect(request.POST.get("next") or "/")
    if not url_has_allowed_host_and_scheme(request.POST.get("next", "/"), allowed_hosts={request.get_host()}):
        resp = redirect("/")
    if theme in codes:
        resp.set_cookie("theme", theme, max_age=3600 * 24 * 365, samesite="Lax")
        if request.user.is_authenticated:
            request.user.theme = theme
            request.user.save(update_fields=["theme"])
    return resp
