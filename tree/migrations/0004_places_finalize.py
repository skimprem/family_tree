"""Места: текстовые поля удаляются, ссылки на справочник получают их имена (шаг 3 из 3)."""
import django.db.models.deletion
from django.db import migrations, models


def fk(label, related):
    return models.ForeignKey(null=True, blank=True, on_delete=django.db.models.deletion.SET_NULL,
                             related_name=related, to="tree.place", verbose_name=label)


class Migration(migrations.Migration):
    dependencies = [("tree", "0003_move_places_data")]

    operations = [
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
