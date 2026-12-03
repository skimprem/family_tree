#!/bin/sh
# Ручное обновление сайта. Обычно не нужно: GitHub Actions обновляет сайт сам после пуша в main.
# Сайт берёт код из GitHub, поэтому сначала запушьте изменения.
#   ./deploy/deploy.sh            — запустить деплой через GitHub Actions (с тестами)
#   ./deploy/deploy.sh --direct   — сразу на сервере, без тестов (спросит пароль sudo)
set -e
if [ "${1:-}" = "--direct" ]; then
  ssh -t "${DEPLOY_HOST:-home}" "sudo /usr/local/bin/family-deploy"
else
  gh workflow run ci.yml --ref main
  echo "Запущено: gh run watch  (или вкладка Actions на GitHub)"
fi
