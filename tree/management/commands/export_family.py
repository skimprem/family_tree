from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from tree import yamlio
from tree.models import Family


class Command(BaseCommand):
    help = "Выгрузить семью в YAML (или zip с фотографиями, если файл оканчивается на .zip)"

    def add_arguments(self, parser):
        parser.add_argument("slug")
        parser.add_argument("output", nargs="?", help="Файл .yaml или .zip; без него — YAML в stdout")
        parser.add_argument("--members", action="store_true", help="Включить участников и роли")

    def handle(self, slug, output=None, members=False, **opts):
        family = Family.objects.filter(slug=slug).first()
        if not family:
            raise CommandError(f"Нет семьи «{slug}»")
        if output and output.endswith(".zip"):
            Path(output).write_bytes(yamlio.export_zip(family, include_members=members))
        else:
            text = yamlio.dump_yaml(yamlio.export_data(family, include_members=members))
            if output:
                Path(output).write_text(text, encoding="utf-8")
            else:
                self.stdout.write(text)
                return
        self.stderr.write(self.style.SUCCESS(f"Записано: {output}"))
