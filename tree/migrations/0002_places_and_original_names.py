"""Справочник мест и написание имён в оригинале.

Текстовые места у людей, союзов и фото переносятся в справочник Place
(одно место на каждое уникальное название в семье), затем поля становятся ссылками.
"""
import re

import django.db.models.deletion
from django.db import migrations, models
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


def fk(label, related):
    return models.ForeignKey(null=True, blank=True, on_delete=django.db.models.deletion.SET_NULL,
                             related_name=related, to="tree.place", verbose_name=label)


class Migration(migrations.Migration):
    dependencies = [("tree", "0001_initial")]

    operations = [
        migrations.CreateModel(
            name="Place",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("key", models.SlugField(help_text="Постоянный идентификатор (для YAML и ссылок)", max_length=80,
                                         verbose_name="Ключ")),
                ("name", models.CharField(help_text="Как пишем по-русски сейчас", max_length=200,
                                          verbose_name="Название")),
                ("orig_lang", models.CharField(blank=True, choices=LANGS, max_length=5, verbose_name="Язык оригинала")),
                ("orig_name", models.CharField(blank=True, max_length=200, verbose_name="Название в оригинале")),
                ("region", models.CharField(blank=True, help_text="Область / губерния / страна — чтобы отличать одноимённые сёла",
                                            max_length=200, verbose_name="Уточнение")),
                ("other_names", models.TextField(blank=True, help_text="По одному в строке, например: Екатеринослав (до 1926)",
                                                 verbose_name="Прежние и другие названия")),
                ("note", models.TextField(blank=True, help_text="Поддерживается Markdown", verbose_name="Заметка")),
                ("search_text", models.TextField(blank=True, editable=False)),
                ("family", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="places",
                                             to="tree.family")),
            ],
            options={"verbose_name": "место", "verbose_name_plural": "места", "ordering": ["name", "region"]},
        ),
        migrations.AddConstraint(
            model_name="place", constraint=models.UniqueConstraint(fields=("family", "key"), name="uniq_place_key")),
        migrations.AddField("person", "orig_lang", models.CharField(blank=True, choices=LANGS, max_length=5,
                                                                    verbose_name="Язык оригинала")),
        migrations.AddField("person", "orig_last_name", models.CharField(blank=True, max_length=100,
                                                                         verbose_name="Фамилия в оригинале")),
        migrations.AddField("person", "orig_first_name", models.CharField(blank=True, max_length=100,
                                                                          verbose_name="Имя в оригинале")),
        migrations.AddField("person", "orig_middle_name", models.CharField(blank=True, max_length=100,
                                                                           verbose_name="Отчество в оригинале")),
        migrations.AddField("person", "orig_maiden_name", models.CharField(
            blank=True, max_length=100, verbose_name="Фамилия при рождении в оригинале")),
        # временные ссылки рядом со старыми текстовыми полями
        migrations.AddField("person", "birth_place_ref", fk("Место рождения", "+")),
        migrations.AddField("person", "death_place_ref", fk("Место смерти", "+")),
        migrations.AddField("person", "burial_place_ref", fk("Место захоронения", "+")),
        migrations.AddField("partnership", "start_place_ref", fk("Место", "+")),
        migrations.AddField("photo", "place_ref", fk("Место", "+")),
        migrations.RunPython(to_places, to_text),
        migrations.RemoveField("person", "birth_place"),
        migrations.RemoveField("person", "death_place"),
        migrations.RemoveField("person", "burial_place"),
        migrations.RemoveField("partnership", "start_place"),
        migrations.RemoveField("photo", "place"),
        migrations.RenameField("person", "birth_place_ref", "birth_place"),
        migrations.RenameField("person", "death_place_ref", "death_place"),
        migrations.RenameField("person", "burial_place_ref", "burial_place"),
        migrations.RenameField("partnership", "start_place_ref", "start_place"),
        migrations.RenameField("photo", "place_ref", "place"),
        migrations.AlterField("person", "birth_place", fk("Место рождения", "born")),
        migrations.AlterField("person", "death_place", fk("Место смерти", "died")),
        migrations.AlterField("person", "burial_place", fk("Место захоронения", "buried")),
        migrations.AlterField("partnership", "start_place", fk("Место", "unions")),
        migrations.AlterField("photo", "place", fk("Место", "photos")),
    ]
