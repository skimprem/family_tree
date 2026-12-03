"""Справочник мест и написание имён в оригинале (шаг 1 из 3: новые таблицы и поля).

Шаг 2 (0003) переносит текстовые места в справочник, шаг 3 (0004) убирает текстовые поля.
Шаги разделены: PostgreSQL не позволяет менять таблицу в той же транзакции, где менялись её данные.
"""
import django.db.models.deletion
from django.db import migrations, models

LANGS = [
    ("uk", "украинский"), ("be", "белорусский"), ("pl", "польский"), ("yi", "идиш"), ("he", "иврит"),
    ("de", "немецкий"), ("lt", "литовский"), ("lv", "латышский"), ("et", "эстонский"), ("ro", "румынский"),
    ("cs", "чешский"), ("sk", "словацкий"), ("hu", "венгерский"), ("fi", "финский"), ("ka", "грузинский"),
    ("hy", "армянский"), ("tt", "татарский"), ("kk", "казахский"), ("en", "английский"), ("fr", "французский"),
    ("la", "латынь"), ("cu", "церковнославянский"),
]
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
    ]
