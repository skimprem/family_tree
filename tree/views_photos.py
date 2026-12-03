import json
import mimetypes
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import http_date
from django.views.decorators.http import require_POST

from . import images
from .access import get_family
from .forms import CommentForm, PhotoForm, PhotoUploadForm
from .models import Person, Photo, PhotoTag, log, normalize


def _send(request, path: Path, content_type=None):
    """Отдать файл: через nginx (X-Accel-Redirect), если настроено, иначе сами."""
    if not path.exists():
        raise Http404
    ctype = content_type or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    if settings.MEDIA_ACCEL_PREFIX:
        rel = path.resolve().relative_to(Path(settings.MEDIA_ROOT).resolve())
        resp = HttpResponse(content_type=ctype)
        resp["X-Accel-Redirect"] = settings.MEDIA_ACCEL_PREFIX.rstrip("/") + "/" + rel.as_posix()
    else:
        resp = FileResponse(open(path, "rb"), content_type=ctype)
        resp["Last-Modified"] = http_date(path.stat().st_mtime)
    # Фото приватные: кэш только в браузере. URL не меняются, пока файл тот же
    resp["Cache-Control"] = "private, max-age=604800"
    return resp


def photo_file(request, pk, size):
    photo = get_object_or_404(Photo.objects.select_related("family"), pk=pk)
    if not photo.family.can_view(request.user):
        raise Http404
    if size == "original":
        resp = _send(request, Path(photo.image.path))
        if request.GET.get("download"):
            ext = Path(photo.image.name).suffix
            resp["Content-Disposition"] = f'attachment; filename="{photo.key}{ext}"'
        return resp
    if size not in settings.PHOTO_SIZES:
        raise Http404
    try:
        return _send(request, images.resized(photo, size), "image/jpeg")
    except (FileNotFoundError, OSError):
        raise Http404


def avatar(request, person_pk, photo_pk):
    person = get_object_or_404(Person.objects.select_related("family"), pk=person_pk)
    if not person.family.can_view(request.user):
        raise Http404
    photo = get_object_or_404(Photo, pk=photo_pk, family=person.family)
    tag = PhotoTag.objects.filter(photo=photo, person=person).first()
    try:
        return _send(request, images.avatar(photo, tag), "image/jpeg")
    except (FileNotFoundError, OSError):
        raise Http404


def gallery(request, slug):
    family = get_family(request, slug)
    qs = family.photos.select_related("place")
    kind = request.GET.get("kind")
    if kind in dict(Photo.KIND_CHOICES):
        qs = qs.filter(kind=kind)
    person = family.people.filter(key=request.GET.get("person")).first() if request.GET.get("person") else None
    if person:
        qs = qs.filter(people=person)
    if request.GET.get("untagged"):
        qs = qs.filter(tags__isnull=True)
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(place__search_text__contains=normalize(q)))
    page = Paginator(qs.distinct(), 48).get_page(request.GET.get("page"))
    return render(request, "tree/gallery.html", {"page": page, "kind": kind, "person": person, "q": q,
                                                 "kinds": Photo.KIND_CHOICES})


def photo_upload(request, slug):
    family = get_family(request, slug, "edit")
    person = family.people.filter(key=request.GET.get("person") or request.POST.get("person")).first()
    form = PhotoUploadForm(request.POST or None, request.FILES or None, family=family)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        created = []
        with transaction.atomic():
            if d["place"] is not None and d["place"].pk is None:
                d["place"].save()
            for i, f in enumerate(d["files"], 1):
                title = d["title"]
                if title and len(d["files"]) > 1:
                    title = f"{title} ({i})"
                photo = Photo(family=family, image=f, kind=d["kind"], title=title, date=d["date"],
                              place=d["place"], source=d["source"], uploaded_by=request.user)
                photo.save()
                if person:
                    PhotoTag.objects.create(photo=photo, person=person)
                    if not person.avatar_id and photo.kind == "photo":
                        person.avatar = photo
                        person.save(update_fields=["avatar"])
                created.append(photo)
        for photo in created:  # превью сразу, чтобы галерея открывалась быстро
            try:
                images.resized(photo, "thumb")
            except OSError:
                pass
        log(family, request.user, f"загрузил(а) фото: {len(created)}", created[0] if len(created) == 1 else None,
            target="" if len(created) == 1 else f"{len(created)} шт.")
        messages.success(request, f"Загружено файлов: {len(created)}. Отметьте людей на фото.")
        return redirect(created[0] if len(created) == 1 else "tree:gallery", *([] if len(created) == 1 else [slug]))
    return render(request, "tree/photo_upload.html", {"form": form, "person": person})


def photo_detail(request, slug, pk):
    family = get_family(request, slug)
    photo = get_object_or_404(Photo.objects.select_related("place"), family=family, pk=pk)
    tags = list(photo.tags.select_related("person"))
    ids = list(family.photos.values_list("pk", flat=True))
    idx = ids.index(photo.pk)
    comments = [c for c in photo.comments.select_related("author") if c.visible_to(request.user, family)]
    tags_json = [{"id": t.person.pk, "key": t.person.key, "name": t.person.full_name, "x": t.x, "y": t.y,
                  "url": t.person.get_absolute_url(), "avatar": t.person.avatar_id == photo.pk} for t in tags]
    return render(request, "tree/photo.html", {
        "photo": photo, "tags": tags, "tags_json": json.dumps(tags_json, ensure_ascii=False),
        "prev_id": ids[idx - 1] if idx > 0 else None, "next_id": ids[idx + 1] if idx + 1 < len(ids) else None,
        "comments": comments, "comment_form": CommentForm(),
    })


def photo_edit(request, slug, pk):
    family = get_family(request, slug, "edit")
    photo = get_object_or_404(Photo, family=family, pk=pk)
    form = PhotoForm(request.POST or None, instance=photo)
    if request.method == "POST":
        if "delete" in request.POST:
            images.drop_cache(photo)
            photo.image.delete(save=False)
            photo.delete()
            log(family, request.user, "удалил(а) фото", target=str(photo))
            messages.success(request, "Фото удалено")
            return redirect("tree:gallery", slug)
        if "rotate" in request.POST:
            _rotate(photo, int(request.POST["rotate"]))
            return redirect("tree:photo_edit", slug, pk)
        if form.is_valid():
            form.save()
            log(family, request.user, "изменил(а) описание фото", photo)
            return redirect(photo)
    return render(request, "tree/photo_form.html", {"form": form, "photo": photo})


def _rotate(photo, degrees):
    from PIL import Image, ImageOps
    if degrees not in (90, -90, 180):
        return
    path = Path(photo.image.path)
    img = ImageOps.exif_transpose(Image.open(path))
    img = img.rotate(-degrees, expand=True)
    fmt = Image.open(path).format or "JPEG"
    img.save(path, fmt, **({"quality": 95} if fmt == "JPEG" else {}))
    photo.width, photo.height = img.size
    from django.utils import timezone
    Photo.objects.filter(pk=photo.pk).update(width=img.width, height=img.height, updated_at=timezone.now())
    images.drop_cache(photo)
    for t in photo.tags.exclude(x=None):  # отметки поворачиваются вместе со снимком
        x, y = t.x, t.y
        t.x, t.y = {90: (100 - y, x), -90: (y, 100 - x), 180: (100 - x, 100 - y)}[degrees]
        t.save()


@require_POST
def photo_tags(request, slug, pk):
    """JSON API отметок: {action: add|move|remove|avatar, person: id, x, y}."""
    family = get_family(request, slug, "edit")
    photo = get_object_or_404(Photo, family=family, pk=pk)
    data = json.loads(request.body or "{}")
    person = get_object_or_404(Person, family=family, pk=data.get("person"))
    action = data.get("action")

    def coord(v):
        return None if v is None else max(0.0, min(100.0, float(v)))

    if action in ("add", "move"):
        tag, created = PhotoTag.objects.get_or_create(photo=photo, person=person)
        tag.x, tag.y = coord(data.get("x")), coord(data.get("y"))
        tag.save()
        if created:
            log(family, request.user, f"отметил(а) на фото: {person.short_name}", photo)
            if not person.avatar_id and photo.kind == "photo":
                person.avatar = photo
                person.save(update_fields=["avatar"])
    elif action == "remove":
        PhotoTag.objects.filter(photo=photo, person=person).delete()
        if person.avatar_id == photo.pk:
            person.avatar = None
            person.save(update_fields=["avatar"])
    elif action == "avatar":
        PhotoTag.objects.get_or_create(photo=photo, person=person)
        person.avatar = photo
        person.save(update_fields=["avatar"])
    else:
        return JsonResponse({"error": "unknown action"}, status=400)
    return JsonResponse({"ok": True})
