from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from tree import yamlio
from tree.models import Family


class Command(BaseCommand):
    help = ("Загрузить семью из YAML или zip. Фото ищутся рядом с YAML (или внутри zip). "
            "Записи с теми же ключами обновляются, новые создаются.")

    def add_arguments(self, parser):
        parser.add_argument("path")
        parser.add_argument("--family", help="slug семьи, если в файле не указан")
        parser.add_argument("--user", help="От чьего имени (логин) — для ленты изменений")
        parser.add_argument("--prune", action="store_true", help="Удалить людей и союзы, которых нет в файле")
        parser.add_argument("--dry-run", action="store_true", help="Только проверить, ничего не менять")

    def handle(self, path, family=None, user=None, prune=False, dry_run=False, **opts):
        p = Path(path)
        if not p.exists():
            raise CommandError(f"Нет файла {path}")
        target = Family.objects.filter(slug=family).first() if family else None
        if family and not target:
            raise CommandError(f"Нет семьи «{family}»")
        try:
            if p.suffix.lower() == ".zip":
                data, files = yamlio.load_bytes(p.read_bytes(), p.name)
            else:
                data, files = yamlio.parse_yaml(p.read_text(encoding="utf-8")), p.parent
        except yamlio.ImportError_ as e:
            raise CommandError(str(e))
        if target is None and isinstance(data, dict):
            slug = (data.get("family") or {}).get("slug")
            target = Family.objects.filter(slug=slug).first() if slug else None
        actor = get_user_model().objects.filter(username=user).first() if user else None
        report = yamlio.import_data(data, user=actor, family=target, files=files, prune=prune, dry_run=dry_run)
        for w in report.warnings:
            self.stderr.write(self.style.WARNING(f"! {w}"))
        if not report.ok:
            for e in report.errors:
                self.stderr.write(self.style.ERROR(f"✗ {e}"))
            raise CommandError(f"Ошибок: {len(report.errors)}, ничего не изменено")
        prefix = "Проверка пройдена, было бы " if dry_run else ""
        self.stdout.write(self.style.SUCCESS(f"{prefix}{report.summary()}"))
