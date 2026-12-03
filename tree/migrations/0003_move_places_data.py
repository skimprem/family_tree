"""Перенос текстовых мест в справочник Place (шаг 2 из 3).

Текстовые места у людей, союзов и фото переносятся в справочник Place
(одно место на каждое уникальное название в семье), затем поля становятся ссылками.
"""
import re

from django.db import migrations
from django.utils.text import slugify

TRANSLIT = str.maketrans({
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh", "з": "z",
    "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r",
    "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh",
    "щ": "shch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
})
LANGS = [
    ("uk", "украинский"), ("be", "белорусский"), ("pl", "польский"), ("yi", "идиш"), ("he", "иврит"),
    ("de", "немецкий"), ("lt", "литовский"), ("lv", "латышский"), ("et", "эстонский"), ("ro", "румынский"),
    ("cs", "чешский"), ("sk", "словацкий"), ("hu", "венгерский"), ("fi", "финский"), ("ka", "грузинский"),
    ("hy", "армянский"), ("tt", "татарский"), ("kk", "казахский"), ("en", "английский"), ("fr", "французский"),
    ("la", "латынь"), ("cu", "церковнославянский"),
]
# (модель, старое текстовое поле, временное поле-ссылка)
MOVES = [("person", "birth_place"), ("person", "death_place"), ("person", "burial_place"),
         ("partnership", "start_place"), ("photo", "place")]


def to_places(apps, schema_editor):
    Place = apps.get_model("tree", "Place")
    cache = {}

    def place_for(family_id, text):
        text = re.sub(r"\s+", " ", text or "").strip()
        if not text:
            return None
        k = (family_id, text.lower())
        if k not in cache:
            base = slugify(text.lower().translate(TRANSLIT))[:50].strip("-") or "place"
            key, n = base, 2
            while Place.objects.filter(family_id=family_id, key=key).exists():
                key, n = f"{base}-{n}", n + 1
            name, _, region = text.partition(", ")
            cache[k] = Place.objects.create(family_id=family_id, key=key, name=name.strip(), region=region.strip(),
                                            search_text=text.lower().replace("ё", "е"))
        return cache[k]

    for model_name, field in MOVES:
        Model = apps.get_model("tree", model_name)
        for obj in Model.objects.exclude(**{field: ""}):
            setattr(obj, f"{field}_ref", place_for(obj.family_id, getattr(obj, field)))
            obj.save(update_fields=[f"{field}_ref"])


def to_text(apps, schema_editor):
    for model_name, field in MOVES:
        Model = apps.get_model("tree", model_name)
        for obj in Model.objects.exclude(**{f"{field}_ref": None}).select_related(f"{field}_ref"):
            p = getattr(obj, f"{field}_ref")
            setattr(obj, field, f"{p.name}, {p.region}" if p.region else p.name)
            obj.save(update_fields=[field])


class Migration(migrations.Migration):
    dependencies = [("tree", "0002_places_and_original_names")]

    operations = [
        migrations.RunPython(to_places, to_text),
    ]
