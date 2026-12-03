#!/bin/sh
# Резервная копия Family Tree: база (pg_dump), оригиналы фото и .env.
# Устанавливается от root в /usr/local/bin/family-backup (см. README, «Резервные копии»).
# Запускается таймером systemd раз в сутки (deploy/systemd/family-backup.*) и перед каждым деплоем.
#
#   family-backup                       база + фото + .env (ежедневная копия; 1-го числа — ежемесячная)
#   family-backup --db-only --tag NAME  только база, например перед деплоем
#
# Хранится: 14 ежедневных, 12 ежемесячных, 10 копий перед деплоем (настраивается переменными ниже).
# Фото — снимки каталога через rsync --link-dest: неизменённые файлы — жёсткие ссылки, места не занимают.
# Превью (media/cache) не копируются: они пересоздаются сами.
set -eu
umask 077

APP_USER=${FAMILY_APP_USER:-useroman}
DIR=${FAMILY_DIR:-/home/$APP_USER/family_tree}
BACKUP_DIR=${FAMILY_BACKUP_DIR:-/var/backups/family-tree}
KEEP_DAILY=${FAMILY_BACKUP_KEEP_DAILY:-14}
KEEP_MONTHLY=${FAMILY_BACKUP_KEEP_MONTHLY:-12}
KEEP_PREDEPLOY=${FAMILY_BACKUP_KEEP_PREDEPLOY:-10}
MIN_FREE_MB=${FAMILY_BACKUP_MIN_FREE_MB:-1024}

DB_ONLY=0
TAG=daily
while [ $# -gt 0 ]; do
  case "$1" in
    --db-only) DB_ONLY=1 ;;
    --tag) TAG=${2:?после --tag нужно имя}; shift ;;
    *) echo "Неизвестный параметр: $1" >&2; exit 2 ;;
  esac
  shift
done
case "$TAG" in *[!a-z0-9-]*|"") echo "--tag: только латиница, цифры и -" >&2; exit 2 ;; esac
if [ "$TAG" = daily ] && [ "$(date +%d)" = 01 ]; then
  TAG=monthly
fi

mkdir -p "$BACKUP_DIR/db" "$BACKUP_DIR/media" "$BACKUP_DIR/config"
chmod 700 "$BACKUP_DIR"

exec 9>"$BACKUP_DIR/.lock"
if ! flock -n 9; then
  echo "Резервное копирование уже идёт" >&2
  exit 1
fi

free_mb=$(df -Pm "$BACKUP_DIR" | awk 'NR==2 {print $4}')
if [ "$free_mb" -lt "$MIN_FREE_MB" ]; then
  echo "Свободно всего ${free_mb} МБ (нужно не меньше ${MIN_FREE_MB}) — копия не сделана" >&2
  exit 1
fi

cd "$DIR"
STAMP=$(date +%Y-%m-%d_%H%M)
DB=$(docker compose ps -q db 2>/dev/null || true)
if [ -z "$DB" ]; then
  if [ "$TAG" = pre-deploy ]; then
    echo "База ещё не запущена — копия перед деплоем не нужна"
    exit 0
  fi
  echo "Контейнер базы не запущен" >&2
  exit 1
fi

# keep КАТАЛОГ СУФФИКС N — оставить N самых новых записей с этим суффиксом (имена начинаются с даты)
keep() {
  ls -1 "$1" | grep -e "$2\$" | sort -r | tail -n +"$(($3 + 1))" | while read -r old; do
    rm -rf "${1:?}/$old"
  done
}

# ---------------------------------------------------------------- база
rm -f "$BACKUP_DIR"/db/*.part
OUT="$BACKUP_DIR/db/family-$STAMP-$TAG.dump"
docker exec "$DB" pg_dump -U family -d family -Fc </dev/null >"$OUT.part"
# проверка: архив читается и в нём есть таблица людей
if ! docker exec -i "$DB" pg_restore --list <"$OUT.part" | grep -q "TABLE public tree_person"; then
  echo "Копия базы не читается — оставлена как $OUT.part для разбора" >&2
  exit 1
fi
mv "$OUT.part" "$OUT"
echo "База: $OUT ($(du -h "$OUT" | cut -f1))"
keep "$BACKUP_DIR/db" "-daily.dump" "$KEEP_DAILY"
keep "$BACKUP_DIR/db" "-monthly.dump" "$KEEP_MONTHLY"
keep "$BACKUP_DIR/db" "-pre-deploy.dump" "$KEEP_PREDEPLOY"

[ "$DB_ONLY" = 1 ] && exit 0

# ---------------------------------------------------------------- фото
WEB=$(docker compose ps -q web)
SRC=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Source}}{{end}}{{end}}' "$WEB")
if [ -z "$SRC" ] || [ ! -d "$SRC" ]; then
  echo "Не найден том с фото (/data контейнера web)" >&2
  exit 1
fi
mkdir -p "$SRC/media"
rm -rf "$BACKUP_DIR"/media/*.part
LAST=$(ls -1d "$BACKUP_DIR"/media/20* 2>/dev/null | sort | tail -n 1 || true)
NEW="$BACKUP_DIR/media/$STAMP-$TAG"
rsync -a --delete --exclude=/cache/ ${LAST:+--link-dest="$LAST"} "$SRC/media/" "$NEW.part/"
mv "$NEW.part" "$NEW"
echo "Фото: $NEW (файлов: $(find "$NEW" -type f | wc -l))"
keep "$BACKUP_DIR/media" "-daily" "$KEEP_DAILY"
keep "$BACKUP_DIR/media" "-monthly" "$KEEP_MONTHLY"

# ---------------------------------------------------------------- настройки (.env — секреты, только root)
LAST_ENV=$(ls -1 "$BACKUP_DIR"/config/env-* 2>/dev/null | sort | tail -n 1 || true)
if [ -f .env ] && ! { [ -n "$LAST_ENV" ] && cmp -s .env "$LAST_ENV"; }; then
  cp .env "$BACKUP_DIR/config/env-$STAMP"
  echo "Настройки: $BACKUP_DIR/config/env-$STAMP"
fi
keep "$BACKUP_DIR/config" "" 5

echo "Всего в $BACKUP_DIR: $(du -sh "$BACKUP_DIR" | cut -f1)"
