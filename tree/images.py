"""Превью фото: создаются один раз и кэшируются на диске рядом с оригиналами.

Сервер скромный, поэтому: JPEG draft-режим (декодирование сразу в уменьшенном
масштабе), без повторной обработки, оригинал отдаётся только по запросу.
"""
import hashlib
from pathlib import Path

from django.conf import settings
from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 200_000_000  # большие архивные сканы — это нормально


def cache_path(name: str) -> Path:
    path = Path(settings.MEDIA_ROOT) / "cache" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _open(path, target):
    img = Image.open(path)
    if img.format == "JPEG":
        img.draft("RGB", (target, target))
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("RGB", "L"):
        background = Image.new("RGB", img.size, (255, 255, 255))
        rgba = img.convert("RGBA")
        background.paste(rgba, mask=rgba.split()[-1])
        img = background
    return img


def _save(img, out: Path):
    tmp = out.with_suffix(".tmp")
    img.convert("RGB").save(tmp, "JPEG", quality=82, optimize=True, progressive=True)
    tmp.replace(out)


def resized(photo, size: str) -> Path:
    target = settings.PHOTO_SIZES[size]
    out = cache_path(f"{size}/{photo.family_id}/{photo.pk}.jpg")
    src = Path(photo.image.path)
    if out.exists() and out.stat().st_mtime >= src.stat().st_mtime:
        return out
    img = _open(src, target)
    img.thumbnail((target, target), Image.LANCZOS)
    _save(img, out)
    return out


def avatar(photo, tag=None, size=240) -> Path:
    """Квадратный портрет: вокруг отметки человека на фото или по центру сверху."""
    sig = f"{photo.pk}:{tag.x if tag else ''}:{tag.y if tag else ''}"
    digest = hashlib.sha1(sig.encode()).hexdigest()[:12]
    out = cache_path(f"avatar/{photo.family_id}/{photo.pk}-{digest}.jpg")
    if out.exists():
        return out
    img = _open(Path(photo.image.path), 1600)
    w, h = img.size
    if tag and tag.x is not None:
        side = int(min(w, h) * 0.32)
        cx, cy = w * tag.x / 100, h * tag.y / 100
    else:
        side = min(w, h)
        cx, cy = w / 2, min(h / 2, side / 2 + h * 0.05)
    left = int(max(0, min(w - side, cx - side / 2)))
    top = int(max(0, min(h - side, cy - side / 2)))
    img = img.crop((left, top, left + side, top + side))
    img = img.resize((size, size), Image.LANCZOS)
    _save(img, out)
    return out


def drop_cache(photo):
    root = Path(settings.MEDIA_ROOT) / "cache"
    for p in list(root.glob(f"*/{photo.family_id}/{photo.pk}.jpg")) + list(
            root.glob(f"avatar/{photo.family_id}/{photo.pk}-*.jpg")):
        p.unlink(missing_ok=True)
