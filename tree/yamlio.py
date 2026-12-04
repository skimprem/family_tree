"""Семья в виде YAML-файла: выгрузка, проверка и загрузка.

Формат (все поля, кроме key, необязательны):

    family:
      slug: ivanovy
      name: Семья Ивановых
      description: ...
      root: ivan-1950            # с кого открывается древо
    places:                      # справочник мест; на него ссылаются по key (или по названию)
      - key: dnipro
        name: Днепр              # как пишем по-русски сейчас
        region: Украина          # уточнение: область / губерния / страна
        original: {lang: uk, name: Дніпро}
        other_names: [Екатеринослав (до 1926), Днепропетровск (1926–2016)]
        coords: [48.4647, 35.0462]  # широта, долгота; можно строкой "48°27′53″N 35°02′46″E"
        precision: approx        # точность координат: exact (по умолчанию) / approx / region
        note:
    people:
      - key: ivan-1950           # постоянный ключ, на него ссылаются остальные записи
        last_name: Иванов
        first_name: Иван
        middle_name: Петрович
        maiden_name:
        other_names: [Серемягин] # как ещё записан в документах: фамилия или «Фамилия Имя Отчество»
        original:                # написание в оригинале (необязательно)
          lang: uk               # uk / be / pl / yi / de / ... (см. tree.models.LANGUAGES)
          last_name: Іванов
          first_name: Іван
          middle_name: Петрович
          maiden_name:
        gender: M                # M / F / U
        birth: {date: 12.05.1950, place: dnipro}   # place: key из places или просто название
        death: {date: ок. 2010, place: Москва, burial: Ваганьковское кладбище}
        living: false
        occupation: инженер
        father: petr-1920
        mother: anna-1925
        child_order: 0
        avatar: photo-12         # ключ фото с портретом
        linked: petrovy/ivan     # этот же человек в другой семье: <slug семьи>/<ключ>
        events:                  # события жизни; нет ключа events — события человека не меняются
          - {kind: education, title: Тверской пединститут, date: 1968, end: 1973, place: tver}
          - kind: military       # residence / move / education / work / military / evacuation /
            date: 1941           # repression / emigration / baptism / award / other
            end: 1945
            title: 3-й Белорусский фронт
            description: Текст в Markdown.
        sources:                 # находки в архивах; нет ключа sources — находки человека не меняются
          - title: Донесение о безвозвратных потерях
            archive: obd         # ключ из tree.archives (obd, pamyat, memsearch, ...) или other
            url: https://obd-memorial.ru/html/info.htm?id=12345
            reference: ЦАМО, ф. 58, оп. 18001, д. 1234
            status: sure         # sure — точно он(а) / maybe — возможно / no — не он(а)
            note:
        bio: |
          Текст в Markdown.
    partnerships:
      - partners: [ivan-1950, maria-1952]
        kind: marriage           # marriage / partner / unknown
        start: {date: 1975, place: Тула}
        end: {date: }
        divorced: false
        note:
    photos:
      - key: wedding-1975
        file: photos/wedding-1975.jpg   # путь внутри zip-архива или рядом с YAML
        kind: photo              # photo / document / other
        title: Свадьба
        date: 1975
        place: Тула
        source: семейный альбом
        description:
        people: [ivan-1950, {person: maria-1952, x: 40.5, y: 22}]
    members:                     # только при загрузке администратором
      - user: anna
        role: operator           # viewer / operator / owner
        person: anna-1985

Место, которого нет в places и в справочнике семьи, создаётся автоматически по названию
(«Тула» или «Ольховка, Тверская губ.» — после запятой уточнение).

Загрузка «сливает» данные: записи с теми же ключами обновляются, новые создаются.
С prune=True люди и союзы, которых нет в файле, удаляются (фото — никогда).
"""
import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from django.contrib.auth import get_user_model
from django.core.files import File
from django.db import transaction

from . import dates, geo
from .archives import ARCHIVES
from .models import (LANGUAGES, ROLE_LEVEL, Family, LifeEvent, Membership, Partnership, Person, Photo, PhotoTag,
                     Place, Source, log, make_slug)

PERSON_TEXT = ["last_name", "first_name", "middle_name", "maiden_name", "occupation", "bio"]
PERSON_KEYS = set(PERSON_TEXT) | {"key", "gender", "birth", "death", "living", "father", "mother", "child_order",
                                  "avatar", "linked", "original", "events", "other_names", "sources"}
SOURCE_KEYS = {"archive", "title", "url", "reference", "status", "note"}
SOURCE_STATUSES = {code for code, _ in Source.STATUS_CHOICES}
LIFE_KEYS = {"kind", "title", "date", "end", "place", "description"}
LIFE_KINDS = {code for code, _ in LifeEvent.KINDS}
ORIG_KEYS = {"lang", "last_name", "first_name", "middle_name", "maiden_name"}
PLACE_KEYS = {"key", "name", "region", "original", "other_names", "coords", "precision", "note"}
PRECISION_CODES = {code for code, _ in geo.PRECISIONS}
LANG_CODES = {code for code, _ in LANGUAGES}
EVENT_KEYS = {"date", "place", "burial"}
UNION_KEYS = {"partners", "kind", "start", "end", "divorced", "note"}
PHOTO_KEYS = {"key", "file", "kind", "title", "date", "place", "source", "description", "people"}


def _unknown(item, allowed, path, report):
    extra = [str(k) for k in item if k not in allowed]
    if extra:
        report.warnings.append(f"{path}: неизвестные поля {', '.join(extra)} — пропущены "
                               "(значение с запятой внутри {{...}} нужно взять в кавычки)")
GENDERS = {"M", "F", "U"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".tif", ".tiff", ".bmp"}


class _Dumper(yaml.SafeDumper):
    pass


def _str_presenter(dumper, data):
    style = "|" if "\n" in data else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)


_Dumper.add_representer(str, _str_presenter)


def _clean(d):
    """Убрать пустые значения, чтобы файл был коротким и читаемым."""
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            v = _clean(v)
        if v in ("", None, {}, []) or (k in ("living", "divorced") and v is False) or (
                k == "child_order" and v == 0):
            continue
        out[k] = v
    return out


# ---------------------------------------------------------------- выгрузка
def export_data(family: Family, include_members=False) -> dict:
    people = family.people.select_related("father", "mother", "avatar", "linked_person__family", "birth_place",
                                          "death_place", "burial_place").prefetch_related("events__place", "sources")
    data = {
        "family": _clean({"slug": family.slug, "name": family.name, "description": family.description,
                          "root": family.root_person.key if family.root_person else ""}),
        "places": [],
        "people": [],
        "partnerships": [],
        "photos": [],
    }
    for pl in family.places.all():
        data["places"].append(_clean({
            "key": pl.key, "name": pl.name, "region": pl.region,
            "original": {"lang": pl.orig_lang, "name": pl.orig_name},
            "other_names": pl.other_names_list,
            "coords": [pl.lat, pl.lon] if pl.has_coords else None,
            "precision": pl.geo_precision if pl.has_coords and pl.geo_precision != "exact" else "",
            "note": pl.note,
        }))
    for p in people.order_by("birth_sort", "pk"):
        data["people"].append(_clean({
            "key": p.key, "last_name": p.last_name, "first_name": p.first_name,
            "middle_name": p.middle_name, "maiden_name": p.maiden_name, "other_names": p.other_names_list,
            "original": {"lang": p.orig_lang, "last_name": p.orig_last_name, "first_name": p.orig_first_name,
                         "middle_name": p.orig_middle_name, "maiden_name": p.orig_maiden_name},
            "gender": p.gender if p.gender != "U" else "",
            "birth": {"date": p.birth_date, "place": _key(p.birth_place)},
            "death": {"date": p.death_date, "place": _key(p.death_place), "burial": _key(p.burial_place)},
            "living": p.is_living, "occupation": p.occupation,
            "father": p.father.key if p.father else "", "mother": p.mother.key if p.mother else "",
            "child_order": p.child_order,
            "avatar": p.avatar.key if p.avatar else "",
            "linked": f"{p.linked_person.family.slug}/{p.linked_person.key}" if p.linked_person else "",
            "events": [_clean({"kind": e.kind, "title": e.title, "date": e.date, "end": e.end_date,
                               "place": _key(e.place), "description": e.description})
                       for e in p.events.all()],
            "sources": [_clean({"title": s.title, "archive": s.archive, "url": s.url, "reference": s.reference,
                                "status": s.status, "note": s.note})
                        for s in sorted(p.sources.all(), key=lambda s: s.pk)],
            "bio": p.bio,
        }))
    for u in family.partnerships.select_related("person1", "person2", "start_place"):
        data["partnerships"].append(_clean({
            "partners": [u.person1.key, u.person2.key], "kind": u.kind if u.kind != "marriage" else "",
            "start": {"date": u.start_date, "place": _key(u.start_place)}, "end": {"date": u.end_date},
            "divorced": u.divorced, "note": u.note,
        }))
    for ph in family.photos.select_related("place").prefetch_related("tags__person"):
        tags = []
        for t in ph.tags.all():
            tags.append({"person": t.person.key, "x": round(t.x, 1), "y": round(t.y, 1)}
                        if t.x is not None else t.person.key)
        ext = Path(ph.image.name).suffix.lower() or ".jpg"
        data["photos"].append(_clean({
            "key": ph.key, "file": f"photos/{ph.key}{ext}", "kind": ph.kind if ph.kind != "photo" else "",
            "title": ph.title, "date": ph.date, "place": _key(ph.place), "source": ph.source,
            "description": ph.description, "people": tags,
        }))
    if include_members:
        data["members"] = [
            _clean({"user": m.user.username, "role": m.role, "person": m.person.key if m.person else ""})
            for m in family.memberships.select_related("user", "person")
        ]
    return {k: v for k, v in data.items() if v}


def _key(place):
    return place.key if place else ""


def dump_yaml(data: dict) -> str:
    return yaml.dump(data, Dumper=_Dumper, allow_unicode=True, sort_keys=False, width=100)


def export_zip(family: Family, include_members=False) -> bytes:
    """YAML + оригиналы фото в одном архиве."""
    data = export_data(family, include_members)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:  # JPEG уже сжаты
        zf.writestr("family.yaml", dump_yaml(data))
        photos = {p.key: p for p in family.photos.all()}
        for item in data.get("photos", []):
            ph = photos[item["key"]]
            try:
                zf.write(ph.image.path, item["file"])
            except FileNotFoundError:
                pass
    return buf.getvalue()


# ---------------------------------------------------------------- загрузка
@dataclass
class Report:
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    created: dict = field(default_factory=dict)
    updated: dict = field(default_factory=dict)
    deleted: dict = field(default_factory=dict)
    family: Family | None = None

    @property
    def ok(self):
        return not self.errors

    def count(self, bucket, kind):
        getattr(self, bucket)[kind] = getattr(self, bucket).get(kind, 0) + 1

    def summary(self):
        names = {"people": "люди", "events": "события жизни", "sources": "находки в архивах", "partnerships": "союзы", "photos": "фото", "members": "участники",
                 "places": "места",
                 "families": "семьи", "family": "описание семьи"}
        parts = []
        for bucket, label in (("created", "создано"), ("updated", "обновлено"), ("deleted", "удалено")):
            items = getattr(self, bucket)
            if items:
                parts.append(f"{label}: " + ", ".join(f"{names.get(k, k)} — {v}" for k, v in items.items()))
        return "; ".join(parts) or "изменений нет"


class ImportError_(Exception):
    pass


def _as_list(data, name, report):
    value = data.get(name) or []
    if not isinstance(value, list):
        report.errors.append(f"{name}: ожидается список")
        return []
    return value


def _event(value, name, path, report):
    """birth: "1890" или birth: {date: 1890, place: ...}"""
    if value is None:
        return {}
    if isinstance(value, (str, int)):
        value = {"date": value}
    if not isinstance(value, dict):
        report.errors.append(f"{path}.{name}: ожидается дата или словарь {{date, place}}")
        return {}
    _unknown(value, EVENT_KEYS, f"{path}.{name}", report)
    d = value.get("date")
    if d not in (None, ""):
        try:
            dates.parse(d)
        except ValueError as e:
            report.errors.append(f"{path}.{name}.date: «{d}» — {e}")
    return {k: ("" if v is None else str(v)) for k, v in value.items()}


def _life_events(value, path, report):
    if value in (None, ""):
        return []
    if not isinstance(value, list):
        report.errors.append(f"{path}: ожидается список событий")
        return []
    out = []
    for i, e in enumerate(value):
        p = f"{path}[{i}]"
        if not isinstance(e, dict):
            report.errors.append(f"{p}: ожидается словарь {{kind, title, date, end, place, description}}")
            continue
        _unknown(e, LIFE_KEYS, p, report)
        kind = _s(e.get("kind")) or "other"
        if kind not in LIFE_KINDS:
            report.errors.append(f"{p}.kind: «{kind}», допустимо: {', '.join(sorted(LIFE_KINDS))}")
        for f in ("date", "end"):
            if _s(e.get(f)):
                try:
                    dates.parse(_s(e.get(f)))
                except ValueError as err:
                    report.errors.append(f"{p}.{f}: «{_s(e.get(f))}» — {err}")
        out.append({"kind": kind, "title": _s(e.get("title")), "date": _s(e.get("date")),
                    "end_date": _s(e.get("end")), "place": _s(e.get("place")),
                    "description": _s(e.get("description"))})
    return out


def _sources(value, path, report):
    if value in (None, ""):
        return []
    if not isinstance(value, list):
        report.errors.append(f"{path}: ожидается список находок")
        return []
    out = []
    for i, e in enumerate(value):
        p = f"{path}[{i}]"
        if not isinstance(e, dict):
            report.errors.append(f"{p}: ожидается словарь {{title, archive, url, reference, status, note}}")
            continue
        _unknown(e, SOURCE_KEYS, p, report)
        item = {k: _s(e.get(k)) for k in SOURCE_KEYS}
        item["status"] = item["status"] or "maybe"
        if not item["title"]:
            report.errors.append(f"{p}.title: не указано, что найдено")
        if item["status"] not in SOURCE_STATUSES:
            report.errors.append(f"{p}.status: «{item['status']}», допустимо: sure / maybe / no")
        if item["archive"] and item["archive"] not in ARCHIVES and item["archive"] != "other":
            report.errors.append(f"{p}.archive: «{item['archive']}» — неизвестный архив, допустимо: "
                                 + ", ".join(sorted(ARCHIVES)) + ", other")
        if item["url"] and not re.match(r"https?://", item["url"]):
            report.errors.append(f"{p}.url: ссылка должна начинаться с http:// или https://")
        out.append(item)
    return out


def _original(value, allowed, path, report):
    """original: {lang: uk, ...} -> словарь строк; язык проверяется по списку."""
    if value in (None, ""):
        return {}
    if not isinstance(value, dict):
        report.errors.append(f"{path}.original: ожидается словарь, например {{lang: uk, name: ...}}")
        return {}
    _unknown(value, allowed, f"{path}.original", report)
    out = {k: _s(v) for k, v in value.items() if k in allowed}
    if out.get("lang") and out["lang"] not in LANG_CODES:
        report.errors.append(f"{path}.original.lang: «{out['lang']}» — неизвестный язык, допустимо: "
                             + ", ".join(sorted(LANG_CODES)))
    return out


def _s(v):
    return "" if v is None else str(v).strip()


def _coords(value, path, report):
    """coords: [широта, долгота] или строка в любом формате, который понимает geo.parse_coords."""
    if value in (None, "", []):
        return None, None
    if isinstance(value, (list, tuple)):
        if len(value) != 2 or not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in value):
            report.errors.append(f"{path}: ожидается [широта, долгота]")
            return None, None
        value = f"{value[0]}, {value[1]}"
    try:
        return geo.parse_coords(str(value))
    except ValueError as e:
        report.errors.append(f"{path}: {e}")
        return None, None


def validate(data, report: Report, family: Family | None):
    """Проверить весь файл до изменения базы. Возвращает нормализованные данные."""
    if not isinstance(data, dict):
        report.errors.append("Файл должен описывать словарь с разделами family / people / ...")
        return None
    fam = data.get("family") or {}
    if not isinstance(fam, dict):
        report.errors.append("family: ожидается словарь")
        fam = {}
    if family is None and not fam.get("slug"):
        report.errors.append("family.slug: не указан адрес семьи")
    if family is not None and fam.get("slug") and fam["slug"] != family.slug:
        report.errors.append(f"family.slug: файл описывает «{fam['slug']}», а загружается в «{family.slug}»")

    places, place_keys = [], set()
    for i, pl in enumerate(_as_list(data, "places", report)):
        path = f"places[{i}]"
        if not isinstance(pl, dict) or not _s(pl.get("name")):
            report.errors.append(f"{path}: нужен словарь с name")
            continue
        _unknown(pl, PLACE_KEYS, path, report)
        key = _s(pl.get("key")) or make_slug(pl["name"], "place")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", key):
            report.errors.append(f"{path}.key: только латиница, цифры, - и _")
        if key in place_keys:
            report.errors.append(f"places[{key}]: ключ повторяется")
        place_keys.add(key)
        orig = _original(pl.get("original"), {"lang", "name"}, f"places[{key}]", report)
        other = pl.get("other_names") or []
        if isinstance(other, str):
            other = [x for x in other.splitlines() if x.strip()]
        if not isinstance(other, list):
            report.errors.append(f"places[{key}].other_names: ожидается список")
            other = []
        lat, lon = _coords(pl.get("coords"), f"places[{key}].coords", report)
        precision = _s(pl.get("precision")) or "exact"
        if precision not in PRECISION_CODES:
            report.errors.append(f"places[{key}].precision: ожидается одно из {', '.join(sorted(PRECISION_CODES))}")
        places.append({"key": key, "name": _s(pl["name"]), "region": _s(pl.get("region")),
                       "orig_lang": orig.get("lang", ""), "orig_name": orig.get("name", ""),
                       "other_names": "\n".join(_s(x) for x in other if _s(x)), "note": _s(pl.get("note")),
                       "lat": lat, "lon": lon, "geo_precision": precision})

    people, keys = [], set()
    existing = set(family.people.values_list("key", flat=True)) if family else set()
    photo_keys = {(_s(p.get("key")) if isinstance(p, dict) else "") for p in _as_list(data, "photos", report)}
    if family:
        photo_keys |= set(family.photos.values_list("key", flat=True))
    for i, p in enumerate(_as_list(data, "people", report)):
        path = f"people[{i}]"
        if not isinstance(p, dict):
            report.errors.append(f"{path}: ожидается словарь")
            continue
        key = _s(p.get("key"))
        if not key:
            report.errors.append(f"{path}: нет key")
            continue
        path = f"people[{key}]"
        _unknown(p, PERSON_KEYS, path, report)
        if not re.fullmatch(r"[A-Za-z0-9_-]+", key):
            report.errors.append(f"{path}.key: только латиница, цифры, - и _")
        if key in keys:
            report.errors.append(f"{path}: ключ повторяется")
        keys.add(key)
        gender = _s(p.get("gender")).upper() or "U"
        if gender not in GENDERS:
            report.errors.append(f"{path}.gender: «{gender}», допустимо M / F / U")
        orig = _original(p.get("original"), ORIG_KEYS, path, report)
        item = {"key": key, "gender": gender, **{f: _s(p.get(f)) for f in PERSON_TEXT},
                **{f"orig_{f}": orig.get(f, "") for f in ORIG_KEYS},
                "birth": _event(p.get("birth"), "birth", path, report),
                "death": _event(p.get("death"), "death", path, report),
                "living": bool(p.get("living")), "father": _s(p.get("father")), "mother": _s(p.get("mother")),
                "avatar": _s(p.get("avatar")), "linked": _s(p.get("linked"))}
        try:
            item["child_order"] = int(p.get("child_order") or 0)
        except (TypeError, ValueError):
            report.errors.append(f"{path}.child_order: должно быть число")
        item["events"] = _life_events(p["events"], f"{path}.events", report) if "events" in p else None
        item["sources"] = _sources(p["sources"], f"{path}.sources", report) if "sources" in p else None
        other = p.get("other_names") or []
        if isinstance(other, str):
            other = [other]
        if not isinstance(other, list):
            report.errors.append(f"{path}.other_names: ожидается список")
            other = []
        item["other_names"] = "\n".join(_s(x) for x in other if _s(x))
        if item["living"] and item["death"].get("date"):
            report.errors.append(f"{path}: living: true, но указана дата смерти")
        people.append(item)

    known = keys | existing
    for item in people:
        for rel in ("father", "mother"):
            if item[rel] and item[rel] not in known:
                report.errors.append(f"people[{item['key']}].{rel}: нет человека с ключом «{item[rel]}»")
            if item[rel] == item["key"]:
                report.errors.append(f"people[{item['key']}].{rel}: ссылается сам на себя")
        if item["avatar"] and item["avatar"] not in photo_keys:
            report.warnings.append(f"people[{item['key']}].avatar: нет фото «{item['avatar']}» — пропущено")
            item["avatar"] = ""
        if item["linked"]:
            slug, _, pkey = item["linked"].partition("/")
            if not Person.objects.filter(family__slug=slug, key=pkey).exists():
                report.warnings.append(f"people[{item['key']}].linked: «{item['linked']}» не найден — пропущено")
                item["linked"] = ""
    _check_cycles(people, family, report)

    unions = []
    seen_pairs = set()
    for i, u in enumerate(_as_list(data, "partnerships", report)):
        path = f"partnerships[{i}]"
        partners = u.get("partners") if isinstance(u, dict) else None
        if isinstance(u, dict):
            _unknown(u, UNION_KEYS, path, report)
        if not isinstance(partners, list) or len(partners) != 2:
            report.errors.append(f"{path}.partners: нужен список из двух ключей")
            continue
        a, b = _s(partners[0]), _s(partners[1])
        for k in (a, b):
            if k not in known:
                report.errors.append(f"{path}.partners: нет человека с ключом «{k}»")
        if a == b:
            report.errors.append(f"{path}: союз человека с самим собой")
        pair = frozenset((a, b))
        if pair in seen_pairs:
            report.errors.append(f"{path}: союз {a} + {b} повторяется")
        seen_pairs.add(pair)
        kind = _s(u.get("kind")) or "marriage"
        if kind not in dict(Partnership.KIND_CHOICES):
            report.errors.append(f"{path}.kind: «{kind}», допустимо marriage / partner / unknown")
        unions.append({"a": a, "b": b, "kind": kind,
                       "start": _event(u.get("start"), "start", path, report),
                       "end": _event(u.get("end"), "end", path, report),
                       "divorced": bool(u.get("divorced")), "note": _s(u.get("note"))})

    photos = []
    for i, ph in enumerate(_as_list(data, "photos", report)):
        path = f"photos[{i}]"
        if not isinstance(ph, dict) or not _s(ph.get("key")):
            report.errors.append(f"{path}: нужен словарь с key")
            continue
        _unknown(ph, PHOTO_KEYS, path, report)
        kind = _s(ph.get("kind")) or "photo"
        if kind not in dict(Photo.KIND_CHOICES):
            report.errors.append(f"{path}.kind: «{kind}», допустимо photo / document / other")
        if ph.get("date") not in (None, ""):
            try:
                dates.parse(ph["date"])
            except ValueError as e:
                report.errors.append(f"{path}.date: «{ph['date']}» — {e}")
        tags = []
        for t in ph.get("people") or []:
            if isinstance(t, dict):
                tk, x, y = _s(t.get("person")), t.get("x"), t.get("y")
            else:
                tk, x, y = _s(t), None, None
            if tk not in known:
                report.errors.append(f"{path}.people: нет человека с ключом «{tk}»")
                continue
            try:
                x = None if x is None else max(0.0, min(100.0, float(x)))
                y = None if y is None else max(0.0, min(100.0, float(y)))
            except (TypeError, ValueError):
                report.errors.append(f"{path}.people[{tk}]: x и y — числа от 0 до 100")
            tags.append((tk, x, y))
        photos.append({"key": _s(ph["key"]), "file": _s(ph.get("file")), "kind": kind,
                       **{f: _s(ph.get(f)) for f in ("title", "date", "place", "source", "description")},
                       "tags": tags})

    members = []
    User = get_user_model()
    for i, m in enumerate(_as_list(data, "members", report)):
        path = f"members[{i}]"
        if not isinstance(m, dict):
            report.errors.append(f"{path}: ожидается словарь")
            continue
        user = User.objects.filter(username=_s(m.get("user"))).first()
        if not user:
            report.errors.append(f"{path}.user: нет пользователя «{m.get('user')}»")
            continue
        role = _s(m.get("role")) or "viewer"
        if role not in ROLE_LEVEL:
            report.errors.append(f"{path}.role: «{role}», допустимо viewer / operator / owner")
        pk = _s(m.get("person"))
        if pk and pk not in known:
            report.errors.append(f"{path}.person: нет человека с ключом «{pk}»")
        members.append({"user": user, "role": role, "person": pk})

    root = _s(fam.get("root"))
    if root and root not in known:
        report.errors.append(f"family.root: нет человека с ключом «{root}»")
    return {"family": {"slug": _s(fam.get("slug")), "name": _s(fam.get("name")),
                       "description": _s(fam.get("description")), "root": root},
            "places": places, "people": people, "partnerships": unions, "photos": photos, "members": members,
            "has_members": "members" in data}


def _check_cycles(people, family, report):
    parents = {}
    if family:
        for key, f, m in family.people.values_list("key", "father__key", "mother__key"):
            parents[key] = {x for x in (f, m) if x}
    for item in people:
        parents[item["key"]] = {x for x in (item["father"], item["mother"]) if x}
    state = {}

    def visit(k, stack):
        if state.get(k) == 2:
            return False
        if state.get(k) == 1:
            report.errors.append("Цикл в родстве: " + " → ".join(stack + [k]))
            return True
        state[k] = 1
        for p in parents.get(k, ()):
            if visit(p, stack + [k]):
                return True
        state[k] = 2
        return False

    for k in list(parents):
        if visit(k, []):
            break


def load_bytes(raw, filename: str):
    """Разобрать .yaml/.yml или .zip (bytes или файловый объект). Возвращает (data, photo_dir_or_zip)."""
    fileobj = io.BytesIO(raw) if isinstance(raw, bytes) else raw
    head = fileobj.read(2)
    fileobj.seek(0)
    if filename.lower().endswith(".zip") or head == b"PK":
        zf = zipfile.ZipFile(fileobj)  # архив читается с диска по частям, а не целиком в память
        names = [n for n in zf.namelist() if n.lower().endswith((".yaml", ".yml")) and not n.startswith("__MACOSX")]
        if not names:
            raise ImportError_("В архиве нет файла .yaml")
        main = sorted(names, key=lambda n: (n.count("/"), n != "family.yaml"))[0]
        base = main.rsplit("/", 1)[0] + "/" if "/" in main else ""
        return parse_yaml(zf.read(main).decode("utf-8")), (zf, base)
    return parse_yaml(fileobj.read().decode("utf-8")), None


def parse_yaml(text: str):
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        where = f" (строка {mark.line + 1}, столбец {mark.column + 1})" if mark else ""
        raise ImportError_(f"Ошибка синтаксиса YAML{where}: {getattr(e, 'problem', e)}")


def _open_file(source, name):
    """source: None | Path (папка) | (ZipFile, base)."""
    if not name or source is None:
        return None
    if isinstance(source, tuple):
        zf, base = source
        for candidate in (base + name, name):
            try:
                return io.BytesIO(zf.read(candidate))
            except KeyError:
                continue
        return None
    path = (Path(source) / name).resolve()
    if Path(source).resolve() not in path.parents or not path.is_file():
        return None
    return open(path, "rb")


def import_data(data, *, user=None, family: Family | None = None, files=None, prune=False,
                dry_run=False, allow_members=True) -> Report:
    report = Report()
    if family is None and isinstance(data, dict) and isinstance(data.get("family"), dict):
        slug = data["family"].get("slug")
        family = Family.objects.filter(slug=slug).first() if slug else None
    norm = validate(data, report, family)
    if norm is None or not report.ok:
        return report
    if norm["has_members"] and not allow_members:
        report.warnings.append("Раздел members пропущен: участников меняет только администратор")
        norm["members"] = []
    try:
        with transaction.atomic():
            _apply(norm, report, user, family, files, prune)
            if dry_run:
                raise _DryRun
    except _DryRun:
        report.family = family
    return report


class _DryRun(Exception):
    pass


def _set(obj, values, report, kind, created):
    changed = False
    for k, v in values.items():
        if getattr(obj, k) != v:
            setattr(obj, k, v)
            changed = True
    if created or changed:
        obj.save()
        report.count("created" if created else "updated", kind)


def _apply(norm, report, user, family, files, prune):
    f = norm["family"]
    if family is None:
        family, created = Family.objects.get_or_create(
            slug=f["slug"], defaults={"name": f["name"] or f["slug"], "created_by": user})
        if created:
            family.description = f["description"]
            family.save(update_fields=["description"])
            report.count("created", "families")
            if user and not user.is_superuser:
                Membership.objects.create(family=family, user=user, role="owner")
    report.family = family
    fam_changes = {k: f[k] for k in ("name", "description") if f[k]}
    if fam_changes and not report.created.get("families"):
        _set(family, fam_changes, report, "family", False)

    # 0) справочник мест
    place_map = {p.key: p for p in family.places.all()}
    for item in norm["places"]:
        place = place_map.get(item["key"])
        created = place is None
        if created:
            place = Place(family=family, key=item["key"])
        _set(place, {k: item[k] for k in ("name", "region", "orig_lang", "orig_name", "other_names", "note",
                                          "lat", "lon", "geo_precision")},
             report, "places", created)
        place_map[item["key"]] = place

    def place_of(ref):
        """key из справочника или название; неизвестное название создаёт место."""
        if not ref:
            return None
        if ref in place_map:
            return place_map[ref]
        before = family.places.count()
        place = Place.resolve(family, ref, create=True)
        if family.places.count() > before:
            report.count("created", "places")
        place_map[place.key] = place
        return place

    existing = {p.key: p for p in family.people.all()}
    touched = set()  # ключи людей, уже учтённых в отчёте как созданные/обновлённые
    # 1) люди без связей
    for item in norm["people"]:
        person = existing.get(item["key"])
        created = person is None
        if created:
            person = Person(family=family, key=item["key"], created_by=user)
        values = {f: item[f] for f in PERSON_TEXT}
        values.update({f"orig_{f}": item[f"orig_{f}"] for f in ORIG_KEYS})
        values.update(other_names=item["other_names"], gender=item["gender"], birth_date=item["birth"].get("date", ""),
                      birth_place=place_of(item["birth"].get("place")), death_date=item["death"].get("date", ""),
                      death_place=place_of(item["death"].get("place")),
                      burial_place=place_of(item["death"].get("burial")),
                      is_living=item["living"], child_order=item["child_order"])
        before = (dict(report.created), dict(report.updated))
        _set(person, values, report, "people", created)
        if (dict(report.created), dict(report.updated)) != before:
            touched.add(item["key"])
        existing[item["key"]] = person

    # 1б) события жизни: если список в файле есть и отличается — заменяем целиком
    for item in norm["people"]:
        if item["events"] is None:
            continue
        person = existing[item["key"]]
        wanted = [(e["kind"], e["title"], e["date"], e["end_date"], place_of(e["place"]), e["description"])
                  for e in item["events"]]
        current = [(e.kind, e.title, e.date, e.end_date, e.place, e.description)
                   for e in person.events.select_related("place")] if person.pk else []
        if wanted != current:
            person.events.all().delete()
            for kind, title, date, end_date, place, description in wanted:
                LifeEvent.objects.create(family=family, person=person, kind=kind, title=title, date=date,
                                         end_date=end_date, place=place, description=description)
            report.count("updated" if current else "created", "events")

    # 1в) находки в архивах — так же: список в файле заменяет прежний
    for item in norm["people"]:
        if item["sources"] is None:
            continue
        person = existing[item["key"]]
        fields = ("title", "archive", "url", "reference", "status", "note")
        wanted = [tuple(s[f] for f in fields) for s in item["sources"]]
        current = [tuple(getattr(s, f) for f in fields) for s in person.sources.order_by("pk")] if person.pk else []
        if wanted != current:
            person.sources.all().delete()
            for values in wanted:
                Source.objects.create(family=family, person=person, created_by=user, **dict(zip(fields, values)))
            report.count("updated" if current else "created", "sources")

    # 2) фото (до аватаров)
    photos = {p.key: p for p in family.photos.all()}
    for item in norm["photos"]:
        photo = photos.get(item["key"])
        created = photo is None
        values = {k: item[k] for k in ("kind", "title", "date", "source", "description")}
        values["place"] = place_of(item["place"])
        if created:
            fh = _open_file(files, item["file"])
            if fh is None:
                report.warnings.append(f"photos[{item['key']}]: файл «{item['file']}» не найден — фото пропущено")
                continue
            ext = Path(item["file"]).suffix.lower()
            if ext not in IMAGE_EXT:
                report.warnings.append(f"photos[{item['key']}]: «{ext}» — не изображение, пропущено")
                continue
            photo = Photo(family=family, key=item["key"], uploaded_by=user, **values)
            with fh:
                photo.image.save(f"{item['key']}{ext}", File(fh), save=False)
            photo.save()
            report.count("created", "photos")
        else:
            _set(photo, values, report, "photos", False)
        photos[item["key"]] = photo
        wanted = {k: (x, y) for k, x, y in item["tags"]}
        for tag in list(photo.tags.select_related("person")):
            if tag.person.key not in wanted:
                tag.delete()
            else:
                x, y = wanted.pop(tag.person.key)
                if (tag.x, tag.y) != (x, y):
                    tag.x, tag.y = x, y
                    tag.save()
        for k, (x, y) in wanted.items():
            PhotoTag.objects.create(photo=photo, person=existing[k], x=x, y=y)

    # 3) связи людей
    for item in norm["people"]:
        person = existing[item["key"]]
        linked = None
        if item["linked"]:
            slug, _, pkey = item["linked"].partition("/")
            linked = Person.objects.filter(family__slug=slug, key=pkey).first()
        values = {"father": existing.get(item["father"]) if item["father"] else None,
                  "mother": existing.get(item["mother"]) if item["mother"] else None,
                  "avatar": photos.get(item["avatar"]) if item["avatar"] else None,
                  "linked_person": linked}
        changed = [k for k, v in values.items() if getattr(person, k) != v]
        if changed:
            for k in changed:
                setattr(person, k, values[k])
            person.save()
            if item["key"] not in touched:
                touched.add(item["key"])
                report.count("updated", "people")

    # 4) союзы
    unions = {frozenset((u.person1.key, u.person2.key)): u
              for u in family.partnerships.select_related("person1", "person2")}
    keep = set()
    for item in norm["partnerships"]:
        pair = frozenset((item["a"], item["b"]))
        keep.add(pair)
        union = unions.get(pair)
        created = union is None
        if created:
            union = Partnership(family=family, person1=existing[item["a"]], person2=existing[item["b"]])
        _set(union, {"kind": item["kind"], "start_date": item["start"].get("date", ""),
                     "start_place": place_of(item["start"].get("place")), "end_date": item["end"].get("date", ""),
                     "divorced": item["divorced"], "note": item["note"]}, report, "partnerships", created)

    # 5) участники
    for item in norm["members"]:
        m, created = Membership.objects.get_or_create(family=family, user=item["user"],
                                                      defaults={"role": item["role"]})
        _set(m, {"role": item["role"], "person": existing.get(item["person"]) if item["person"] else None},
             report, "members", created)

    if f["root"]:
        if family.root_person_id != existing[f["root"]].pk:
            family.root_person = existing[f["root"]]
            family.save(update_fields=["root_person"])

    if prune:
        listed = {i["key"] for i in norm["people"]}
        for pair, union in unions.items():
            if pair not in keep:
                union.delete()
                report.count("deleted", "partnerships")
        for key, person in existing.items():
            if key not in listed:
                person.delete()
                report.count("deleted", "people")
    log(family, user, "загрузил(а) YAML", target=report.summary())

