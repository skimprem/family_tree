# Family Tree

Закрытый семейный сайт: генеалогическое древо, архивные фото и документы, воспоминания родственников.
Адрес в продакшене — https://family.grav.live.

## Возможности

- **Несколько семей.** Каждая семья — отдельное древо со своими участниками. Один человек может быть
  владельцем своей семьи и зрителем в чужой. Профиль человека можно связать с ним же в другой семье
  (поле «Этот же человек в другой семье»): например, жена есть и в вашем древе, и в древе своих родителей.
- **Роли в семье:**
  | Роль | Что может |
  |---|---|
  | `viewer` — зритель | смотреть, писать комментарии и замечания для редакторов |
  | `operator` — редактор | добавлять и править людей, связи, фото, отмечать людей на фото, закрывать замечания |
  | `owner` — владелец | всё, что редактор, + участники, приглашения, настройки, удаление семьи |
  | `admin` — суперпользователь | всё во всех семьях, редактирование через YAML, Django-админка |
- **Древо** (раскладку считает браузер, сервер отдаёт один JSON):
  «песочные часы» — предки сверху, потомки с супругами снизу; «потомки» — всё нисходящее древо;
  «веер предков» — круговая диаграмма до 8 поколений. Перетаскивание, колесо/щипок для масштаба,
  клик по карточке — сделать центром, двойной клик — профиль, поиск по имени, ▲/▼ — скрытые поколения.
  Несколько браков, разводы (пунктир), дети от разных браков.
  **Выгрузка в PDF** (кнопка «⤓ PDF»): открытое древо целиком — вид, число поколений, написание имён —
  одной страницей по размеру древа или на A4/A3, с фото или без. PDF векторный, текст ищется,
  шрифты PT Serif / PT Sans с кириллицей вшиваются; собирает браузер (jsPDF + svg2pdf.js из `static/vendor`,
  грузятся только при нажатии), сервер не нагружается.
- **Братья и сёстры** связываются через общих родителей. Если у человека родители не указаны, кнопка
  «＋ брат / сестра» всё равно есть: выбранные в форме родители станут общими, а если их не выбрать,
  добавляется **отец без имени** (фамилия — при рождении, в мужской форме; в биографии пометка
  «добавлен автоматически»). Его карточку потом дополняют — связь братьев и сестёр сохраняется.
- **Написание в оригинале.** У человека — язык (украинский, белорусский, польский, идиш…) и фамилия, имя,
  отчество, фамилия при рождении так, как в документах. Под полями — кнопки букв выбранного языка
  (і ї є ґ ʼ…), раскладку переключать не нужно. На древе — переключатель «Аа в оригинале»;
  поиск находит человека по любому написанию.
- **Справочник мест.** Место вводится один раз: русское название, уточнение (область / губерния / страна),
  название в оригинале и прежние названия («Екатеринослав (до 1926)»). У людей, браков и фото место выбирается
  с подсказками, новое название само попадает в справочник. Страница места — кто здесь родился, умер,
  похоронен, какие фото сняты. Дубликаты объединяются, названия дубля сохраняются в «других названиях».
- **Места на карте.** В форме места — карта: точку ставят кликом, кнопкой «Найти по названию»
  (OpenStreetMap Nominatim, сначала по русскому названию, потом по оригиналу) или вставляют координаты
  из Google / Яндекс Карт и Википедии (`48.4647, 35.0462`, `48°27′53″ с. ш. 35°02′46″ в. д.`).
  Для исчезнувших сёл — точность «примерно» или «только район», на карте это круг. Список мест
  показывает, какие ещё не отмечены. Координаты есть в YAML (`coords`) и в GEDCOM (`MAP/LATI/LONG`).
- **Карта семьи** (меню «Карта»): все отмеченные места с числом событий — рождения, смерти, захоронения,
  свадьбы, фото; клик по метке — кто здесь родился, умер, на каких фото. Фильтр «кто»: все, один человек,
  предки, линия отца, линия матери, потомки. Ползунок по годам и кнопка ▶ показывают, как семья
  расселялась; «Пути» — линии от места рождения к месту смерти. Со страницы человека — «Предки на карте».
  Данные встроены в страницу, рисует браузер.
- **Жизненный путь.** События жизни человека — учёба, работа, служба, переезды, эвакуация, репрессии,
  эмиграция, крещение, награды — с датой или периодом («1941 — 1945») и местом. В профиле — лента от рождения
  до смерти (с браками) и карта маршрута с номерами по порядку; на карте семьи — тип «Жизнь», а «Пути»
  проходят через все места человека. В YAML — список `events` у человека, в GEDCOM — `RESI`, `EDUC`, `OCCU`,
  `EMIG`, `BAPM` или `EVEN` с `TYPE`.
- **Неточные даты, как в архивах:** `1890`, `05.1890`, `12.05.1890`, `ок. 1890`, `до 1917`, `после 1945`,
  `1890-1895`, `12 мая 1890`. Сортировка и возраст считаются по ним. Рядом с каждым полем даты —
  галочка «не точно»: она сохраняет дату как «ок. …» (в GEDCOM — `ABT`).
- **Фото и документы:** загрузка пачкой, оригиналы хранятся без изменений, превью создаются один раз и
  кэшируются; отметки людей на снимке (точка на лице), портрет человека вырезается вокруг отметки;
  поворот; доступ к каждому файлу проверяется (фото чужой семьи не открыть даже по прямой ссылке).
- **Комментарии и замечания.** Комментарии видят все участники; замечание для редакторов — только
  редакторы и автор. Счётчик открытых замечаний в шапке, отметка «решено».
- **Приглашения по ссылке** с ролью, сроком и числом использований — регистрация только по ним.
- **Лента изменений**, «Это я» (привязка своей учётной записи к человеку в древе).
- **Экспорт:** zip (YAML + оригиналы фото — это и резервная копия), YAML, GEDCOM 5.5.1 для
  генеалогических программ (Gramps, MyHeritage и т.п.).
- **Темы:** Пергамент, Светлая, Тёмная, Лес, Море (меню 🎨, запоминается в профиле).
- **Вход** по логину и паролю; блокировка на 15 минут после 10 неверных паролей подряд;
  вход в Django-админку идёт через ту же форму. Второй фактор подключается без переделки входа — см. ниже.

## Редактирование через YAML (администратор)

Меню пользователя → «Редактор YAML» (или `/f/<семья>/yaml/`): текст семьи открывается в редакторе,
«Проверить» показывает, что изменится, «Применить» — сохраняет. Можно загрузить `.yaml` или `.zip` с фото.
Записи сопоставляются по `key`: совпадающие обновляются, новые создаются. С галочкой «Удалить…» люди
и союзы, которых нет в файле, удаляются (фото — никогда). При любой ошибке не меняется ничего.

Полное описание формата — в начале [tree/yamlio.py](tree/yamlio.py), пример — [examples/demo-family.yaml](examples/demo-family.yaml).
Подвох YAML: значение с запятой внутри `{...}` берите в кавычки — `{place: "Тула, Тульская губ."}`
(иначе импорт предупредит о «неизвестном поле»).

Из командной строки:

```bash
manage.py export_family demo                     # YAML в stdout
manage.py export_family demo backup.zip --members  # архив с фото и участниками
manage.py import_family family.yaml --dry-run    # проверить
manage.py import_family backup.zip --prune       # загрузить, удалив лишних
```

## Запуск для разработки (SQLite)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py createsuperuser
.venv/bin/python manage.py import_family examples/demo-family.yaml   # демо-семья, по желанию
.venv/bin/python manage.py runserver
```

База, кэш и фото лежат в `var/`. Тесты: `.venv/bin/python manage.py test`.

## Продакшен (сервер `home`, как у easyeng)

Docker Compose: PostgreSQL 16 + gunicorn (2 процесса × 4 потока), порт `127.0.0.1:8002`,
снаружи — nginx хоста с сертификатом Let's Encrypt. Фото и кэш превью — в томе `appdata`, база — в `pgdata`.
Миграции применяются при старте контейнера.

### Автодеплой

Каждый пуш в `main` запускает GitHub Actions ([.github/workflows/ci.yml](.github/workflows/ci.yml)):
тесты → при успехе ssh на сервер → `/usr/local/bin/family-deploy` ([deploy/server-deploy.sh](deploy/server-deploy.sh)):
`git reset --hard origin/main`, `docker compose up -d --build`, проверка `/healthz`.
На сервере `~/family_tree` — клон этого репозитория; `.env` и тома docker деплой не трогает.

Безопасность: ключ CI записан в `~/.ssh/authorized_keys` с `command="sudo -n /usr/local/bin/family-deploy",restrict` —
он может только запустить деплой, без shell и проброса портов. Скрипт принадлежит root, sudo без пароля разрешён
только для него ([deploy/sudoers-family-deploy](deploy/sudoers-family-deploy)). Деплой включается переменной
репозитория `DEPLOY_ENABLED=true`; секреты `DEPLOY_SSH_KEY`, `DEPLOY_KNOWN_HOSTS`, `DEPLOY_HOST`, `DEPLOY_USER`.

Вручную: `./deploy/deploy.sh` (через Actions, с тестами) или `./deploy/deploy.sh --direct` (сразу на сервере).

Подготовка нового сервера:

```bash
git clone https://github.com/skimprem/family_tree.git ~/family_tree && cd ~/family_tree
cp .env.example .env    # DJANGO_SECRET_KEY и POSTGRES_PASSWORD: python3 -c "import secrets; print(secrets.token_urlsafe(50))"
                        # DJANGO_ALLOWED_HOSTS=family.grav.live (без https://)
                        # DJANGO_CSRF_TRUSTED_ORIGINS=https://family.grav.live, DJANGO_SECURE_COOKIES=1
sudo install -o root -g root -m 755 deploy/server-deploy.sh /usr/local/bin/family-deploy
sudo install -o root -g root -m 440 deploy/sudoers-family-deploy /etc/sudoers.d/family-deploy && sudo visudo -c
sudo family-deploy
sudo docker compose exec web python manage.py createsuperuser
# nginx: блок из deploy/nginx-family.conf в /etc/nginx/sites-available/grav-live, затем
sudo nginx -t && sudo systemctl reload nginx && sudo certbot --nginx -d family.grav.live
```

Если `deploy/server-deploy.sh` изменился, его нужно переустановить командой `sudo install` выше: копия в
`/usr/local/bin` намеренно не обновляется сама.

### Резервные копии

[deploy/backup.sh](deploy/backup.sh) (на сервере — `/usr/local/bin/family-backup`) каждую ночь кладёт в
`/var/backups/family-tree/` (доступ только root):

| Что | Где | Сколько хранится |
|---|---|---|
| база (`pg_dump -Fc`, проверяется после записи) | `db/family-<дата>-daily.dump` | 14 дней; 1-го числа — `monthly`, 12 месяцев |
| оригиналы фото (снимки через `rsync --link-dest`: неизменённые файлы не занимают места) | `media/<дата>-daily/` | так же |
| `.env` (только при изменении) | `config/env-<дата>` | 5 последних |
| база перед каждым деплоем (до миграций) | `db/family-<дата>-pre-deploy.dump` | 10 последних |

Установка (один раз; `server-deploy.sh` тоже переустановить — в нём копия перед деплоем):

```bash
cd ~/family_tree
sudo install -o root -g root -m 755 deploy/backup.sh /usr/local/bin/family-backup
sudo install -o root -g root -m 755 deploy/server-deploy.sh /usr/local/bin/family-deploy
sudo install -o root -g root -m 644 deploy/systemd/family-backup.service deploy/systemd/family-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now family-backup.timer
sudo family-backup                                   # первая копия сразу
systemctl list-timers family-backup.timer            # когда следующая
journalctl -u family-backup -n 20                    # отчёт последней
```

Восстановление:

```bash
cd ~/family_tree
sudo ls /var/backups/family-tree/db/                 # выбрать копию
# база целиком (сайт на минуту останавливается)
sudo docker compose stop web
sudo sh -c 'docker exec -i $(docker compose ps -q db) pg_restore -U family -d family --clean --if-exists \
  < /var/backups/family-tree/db/family-2026-12-03_0330-daily.dump'
sudo docker compose start web
# фото: вернуть удалённые файлы из снимка (существующие не трогаются)
VOL=$(sudo docker inspect -f '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Source}}{{end}}{{end}}' $(sudo docker compose ps -q web))
sudo rsync -a --ignore-existing /var/backups/family-tree/media/2026-12-03_0330-daily/ "$VOL/media/"
```

Копии лежат на том же диске, что и сайт, — от поломки диска или сервера они не спасут. Время от времени
скачивайте архив семьи («Настройки семьи» → zip: YAML + оригиналы фото) к себе. Выгрузки содержат личные
данные родственников — не кладите их в репозиторий (`*.zip`, `*.sql`, `*.ged`, `*.dump` в `.gitignore`).

## Устройство

| Модуль | Что внутри |
|---|---|
| `accounts` | пользователь (`AUTH_USER_MODEL`), вход в два шага, темы, профиль |
| `accounts/twofactor.py` | точка расширения для 2FA |
| `tree/models.py` | Family, Membership, Invitation, Place, Person, Partnership, LifeEvent, Photo, PhotoTag, Comment, Activity |
| `tree/dates.py` | разбор неточных дат |
| `tree/geo.py` | разбор и форматирование координат |
| `tree/yamlio.py` | YAML: выгрузка, проверка, загрузка |
| `tree/gedcom.py` | выгрузка GEDCOM |
| `tree/images.py` | превью и портреты (Pillow, draft-режим JPEG, кэш на диске) |
| `static/js/tree.js` | раскладка и отрисовка древа (SVG, без библиотек) |
| `static/js/photo.js` | отметки на фото |
| `static/js/placemap.js` | карты мест (Leaflet из `static/vendor/leaflet`, без CDN) |
| `static/js/familymap.js` | карта семьи: фильтры, годы, пути |

Родство хранится как у GEDCOM-программ: у человека `father` и `mother`, браки — отдельные записи
`Partnership` (с датами, разводом). Циклы в родстве запрещены и в формах, и в YAML.
Фронтенд — шаблоны Django и ванильный JS, без сборки и внешних CDN. Карту сервер не рисует: браузер
берёт подложку у поставщика тайлов (по умолчанию OpenStreetMap) и отправляет ему только адрес сайта
в Referer — имена и данные семьи туда не уходят.

### Двухфакторная аутентификация (на будущее)

Вход уже двухшаговый: после верного пароля `accounts.twofactor.factor_for(user)` решает, нужен ли код.
Чтобы включить, например, TOTP: класс-наследник `SecondFactor` с `verify()` (и `send()` для SMS/почты),
путь к нему в `TWO_FACTOR_METHODS` в настройках, `User.two_factor_method` / `two_factor_secret` у пользователя.
Страница ввода кода (`/accounts/login/verify/`) и логика входа уже готовы.

## Переменные окружения

`DJANGO_SECRET_KEY` (обязателен при `DJANGO_DEBUG=0`), `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`,
`DJANGO_CSRF_TRUSTED_ORIGINS`, `DJANGO_SECURE_COOKIES`, `DATABASE_URL` (без неё — SQLite),
`FAMILY_VAR_DIR`, `DJANGO_STATIC_ROOT`, `MAX_PHOTO_UPLOAD_MB` (40), `MAX_IMPORT_UPLOAD_MB` (300),
`MAP_TILES_URL`, `MAP_TILES_ATTRIBUTION`, `MAP_TILES_MAX_ZOOM`, `MAP_GEOCODER_URL` (подложка карты и поиск
координат; пустой `MAP_GEOCODER_URL` убирает кнопку «Найти»),
`MEDIA_ACCEL_PREFIX` — если задан, файлы отдаёт nginx через `X-Accel-Redirect` (нужен `internal`-location
с доступом к каталогу фото).
