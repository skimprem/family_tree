#!/bin/sh
# Выкладка на сервер: копирует код в ~/family_tree на хосте `home` (см. ~/.ssh/config)
# и пересобирает контейнеры. .env на сервере не трогается.
#   ./deploy/deploy.sh
set -e
HOST=${DEPLOY_HOST:-home}
DIR=${DEPLOY_DIR:-family_tree}
cd "$(dirname "$0")/.."
rsync -az --delete \
  --exclude .git --exclude .venv --exclude var --exclude data --exclude .env \
  --exclude '__pycache__' --exclude '*.pyc' --exclude staticfiles \
  ./ "$HOST:$DIR/"
if ! ssh "$HOST" "test -f $DIR/.env"; then
  echo "Код скопирован. На сервере нет $DIR/.env — создайте его из .env.example и запустите скрипт снова."
  exit 1
fi
# docker на сервере требует sudo — ssh -t, чтобы ввести пароль
ssh -t "$HOST" "cd $DIR && sudo docker compose up -d --build && sudo docker compose ps"
