import zipfile

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.forms import SignupForm

from . import gedcom, yamlio
from .access import get_family, require_superuser
from .forms import AddMemberForm, FamilySettingsForm, InvitationForm, MemberForm, YamlForm
from .models import ROLE_LEVEL, Invitation, Membership, Person, log


def family_settings(request, slug):
    family = get_family(request, slug, "manage")
    form = FamilySettingsForm(request.POST or None, instance=family)
    if request.method == "POST":
        if "delete" in request.POST:
            if request.POST.get("confirm") != family.slug:
                messages.error(request, "Для удаления введите адрес семьи")
            else:
                family.delete()
                messages.success(request, "Семья удалена")
                return redirect("tree:home")
        elif form.is_valid():
            form.save()
            log(family, request.user, "изменил(а) настройки семьи")
            messages.success(request, "Сохранено")
            return redirect("tree:settings", family.slug)
    return render(request, "tree/settings.html", {"form": form})


def members(request, slug):
    family = get_family(request, slug, "manage")
    owner_rights = request.user.is_superuser or family.role_of(request.user) == "owner"
    inv_form = InvitationForm(request.POST if "invite" in request.POST else None, can_grant_owner=owner_rights)
    add_form = AddMemberForm(request.POST if "add" in request.POST else None)
    if request.method == "POST":
        if "invite" in request.POST and inv_form.is_valid():
            inv = inv_form.save(commit=False)
            inv.family, inv.created_by = family, request.user
            inv.save()
            messages.success(request, "Приглашение создано — скопируйте ссылку и отправьте")
            return redirect("tree:members", slug)
        if "add" in request.POST and add_form.is_valid():
            user = add_form.cleaned_data["username"]
            Membership.objects.update_or_create(family=family, user=user,
                                                defaults={"role": add_form.cleaned_data["role"]})
            log(family, request.user, f"добавил(а) участника {user}")
            return redirect("tree:members", slug)
        if "revoke" in request.POST:
            Invitation.objects.filter(family=family, pk=request.POST["revoke"]).delete()
            return redirect("tree:members", slug)
        if "member" in request.POST:
            m = get_object_or_404(Membership, family=family, pk=request.POST["member"])
            if "remove" in request.POST:
                if m.role == "owner" and family.memberships.filter(role="owner").count() == 1:
                    messages.error(request, "Нельзя убрать единственного владельца")
                else:
                    m.delete()
                    log(family, request.user, f"убрал(а) участника {m.user}")
            else:
                form = MemberForm(request.POST, instance=m, prefix=f"m{m.pk}")
                if form.is_valid():
                    if m.role == "owner" and form.cleaned_data["role"] != "owner" and \
                            family.memberships.filter(role="owner").count() == 1:
                        messages.error(request, "В семье должен остаться хотя бы один владелец")
                    else:
                        form.save()
                else:
                    for errors in form.errors.values():
                        for e in errors:
                            messages.error(request, f"{m.user}: {e}")
            return redirect("tree:members", slug)
    rows = [(m, MemberForm(instance=m, prefix=f"m{m.pk}"))
            for m in family.memberships.select_related("user", "person").order_by("-role", "user__username")]
    invitations = family.invitations.filter(expires_at__gt=timezone.now())
    return render(request, "tree/members.html", {"rows": rows, "inv_form": inv_form, "add_form": add_form,
                                                 "invitations": invitations})


def invite_accept(request, token):
    inv = Invitation.objects.select_related("family").filter(token=token).first()
    if not inv or not inv.is_valid:
        return render(request, "tree/invite_invalid.html", status=410)
    family = inv.family
    if request.user.is_authenticated:
        if request.method == "POST":
            m, created = Membership.objects.get_or_create(family=family, user=request.user,
                                                          defaults={"role": inv.role})
            if not created and ROLE_LEVEL[inv.role] > ROLE_LEVEL[m.role]:
                m.role = inv.role
                m.save(update_fields=["role"])
            Invitation.objects.filter(pk=inv.pk).update(uses=inv.uses + 1)
            log(family, request.user, "присоединился(ась) к семье")
            return redirect(family)
        return render(request, "tree/invite.html", {"inv": inv, "family_inv": family})
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()
            Membership.objects.create(family=family, user=user, role=inv.role)
            Invitation.objects.filter(pk=inv.pk).update(uses=inv.uses + 1)
            log(family, user, "присоединился(ась) к семье")
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(request, f"Добро пожаловать в «{family.name}»!")
        return redirect(family)
    return render(request, "tree/invite.html", {"inv": inv, "family_inv": family, "form": form})


# ---------------------------------------------------------------- YAML и GEDCOM
def export_yaml(request, slug):
    family = get_family(request, slug, "edit")
    text = yamlio.dump_yaml(yamlio.export_data(family, include_members=request.user.is_superuser))
    resp = HttpResponse(text, content_type="application/x-yaml; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{family.slug}.yaml"'
    return resp


def export_zip(request, slug):
    family = get_family(request, slug, "edit")
    resp = HttpResponse(yamlio.export_zip(family, include_members=request.user.is_superuser),
                        content_type="application/zip")
    stamp = timezone.localdate().isoformat()
    resp["Content-Disposition"] = f'attachment; filename="{family.slug}-{stamp}.zip"'
    return resp


def export_gedcom(request, slug):
    family = get_family(request, slug, "edit")
    resp = HttpResponse(gedcom.export(family), content_type="text/plain; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{family.slug}.ged"'
    return resp


def yaml_editor(request, slug=None):
    """Редактирование семьи YAML-файлом. Только администратор (суперпользователь)."""
    require_superuser(request)
    family = get_family(request, slug) if slug else None
    report = None
    form = YamlForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        upload = form.cleaned_data["upload"]
        dry_run = "apply" not in request.POST
        try:
            if upload and upload.size > settings.MAX_IMPORT_UPLOAD_BYTES:
                raise yamlio.ImportError_("Файл слишком большой")
            if upload:
                data, files = yamlio.load_bytes(upload, upload.name)
            else:
                data, files = yamlio.parse_yaml(form.cleaned_data["text"]), None
            report = yamlio.import_data(data, user=request.user, family=family, files=files,
                                        prune=form.cleaned_data["prune"], dry_run=dry_run)
        except yamlio.ImportError_ as e:
            report = yamlio.Report(errors=[str(e)])
        except UnicodeDecodeError:
            report = yamlio.Report(errors=["Файл не в кодировке UTF-8"])
        except zipfile.BadZipFile:
            report = yamlio.Report(errors=["Повреждённый zip-архив"])
        if report.ok and not dry_run:
            messages.success(request, f"Загружено: {report.summary()}")
            for w in report.warnings:
                messages.warning(request, w)
            return redirect("tree:yaml", report.family.slug)
    elif family and request.method == "GET":
        form = YamlForm(initial={"text": yamlio.dump_yaml(yamlio.export_data(family, include_members=True))})
    return render(request, "tree/yaml.html", {"form": form, "report": report, "target": family})


@require_POST
def set_me(request, slug):
    """«Это я» — связать свою учётную запись с человеком в древе (action=unset — снять связь)."""
    family = get_family(request, slug)
    person = get_object_or_404(Person, family=family, pk=request.POST.get("person"))
    m = Membership.objects.filter(family=family, user=request.user).first()
    if request.POST.get("action") == "unset":
        if m and m.person_id == person.pk:
            m.person = None
            m.save(update_fields=["person"])
            messages.info(request, f"Связь снята: {person.full_name} больше не отмечен(а) как вы")
        return redirect(person)
    other = (Membership.objects.filter(family=family, person=person).exclude(user=request.user)
             .select_related("user").first())
    if other:
        messages.error(request, f"{person.full_name} уже связан(а) с учётной записью «{other.user}». "
                                "Если это ошибка — напишите владельцу семьи.")
        return redirect(person)
    if m is None:
        # администратор видит все семьи без членства (например, семья загружена из YAML) — заводим его
        m = Membership.objects.create(family=family, user=request.user, role="viewer")
    m.person = person
    m.save(update_fields=["person"])
    log(family, request.user, "отметил(а), что это он(а):", person)
    messages.success(request, f"Готово: в древе «{family.name}» вы — {person.full_name}. "
                              "Ссылка на карточку теперь в меню пользователя и в профиле.")
    return redirect(person)
