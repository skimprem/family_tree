#!/bin/sh
# Обновление сайта на сервере: код из GitHub (ветка main) -> пересборка контейнеров -> проверка.
# Устанавливается от root в /usr/local/bin/family-deploy (см. README, «Автодеплой»),
# запускается GitHub Actions через ssh-ключ, которому разрешена только эта команда.
# .env и docker-тома (база, фото) не трогаются.
set -eu
APP_USER=useroman
DIR=/home/$APP_USER/family_tree
HOST=family.grav.live
PORT=8002

cd "$DIR"
sudo -u "$APP_USER" git fetch --quiet origin main
sudo -u "$APP_USER" git reset --hard --quiet origin/main
echo "Версия: $(sudo -u "$APP_USER" git log -1 --format='%h %s')"

# Копия базы перед обновлением: миграции меняют таблицы, откатиться можно будет из неё
if [ -x /usr/local/bin/family-backup ]; then
  /usr/local/bin/family-backup --db-only --tag pre-deploy || {
    echo "Резервная копия не удалась — деплой остановлен, сайт работает на прежней версии" >&2
    exit 1
  }
fi

docker compose up -d --build --remove-orphans
docker image prune -f >/dev/null

# Ждём, пока приложение поднимется (миграции идут при старте контейнера)
for i in $(seq 1 30); do
  if curl -fsS -o /dev/null -H "Host: $HOST" "http://127.0.0.1:$PORT/healthz"; then
    echo "Сайт отвечает, деплой завершён"
    exit 0
  fi
  sleep 2
done
echo "Сайт не ответил за 60 секунд:" >&2
docker compose ps >&2
docker compose logs --tail 50 web >&2
exit 1
