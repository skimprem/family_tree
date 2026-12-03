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
- **Неточные даты, как в архивах:** `1890`, `05.1890`, `12.05.1890`, `ок. 1890`, `до 1917`, `после 1945`,
  `1890-1895`, `12 мая 1890`. Сортировка и возраст считаются по ним.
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

Первый запуск:

```bash
./deploy/deploy.sh                       # копирует код в ~/family_tree; без .env остановится
ssh home
cd ~/family_tree
cp .env.example .env                     # DJANGO_SECRET_KEY, POSTGRES_PASSWORD;
                                         # DJANGO_ALLOWED_HOSTS=family.grav.live
                                         # DJANGO_CSRF_TRUSTED_ORIGINS=https://family.grav.live
                                         # DJANGO_SECURE_COOKIES=1
sudo docker compose up -d --build
sudo docker compose exec web python manage.py createsuperuser
# nginx: добавить блок из deploy/nginx-family.conf в /etc/nginx/sites-enabled/grav-live
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d family.grav.live
```

Обновление — `./deploy/deploy.sh`. Резервная копия: архив каждой семьи из настроек семьи
(или `docker compose exec web python manage.py export_family <slug> /data/backup.zip --members`)
плюс `docker compose exec db pg_dump -U family family > family.sql`.

## Устройство

| Модуль | Что внутри |
|---|---|
| `accounts` | пользователь (`AUTH_USER_MODEL`), вход в два шага, темы, профиль |
| `accounts/twofactor.py` | точка расширения для 2FA |
| `tree/models.py` | Family, Membership, Invitation, Person, Partnership, Photo, PhotoTag, Comment, Activity |
| `tree/dates.py` | разбор неточных дат |
| `tree/yamlio.py` | YAML: выгрузка, проверка, загрузка |
| `tree/gedcom.py` | выгрузка GEDCOM |
| `tree/images.py` | превью и портреты (Pillow, draft-режим JPEG, кэш на диске) |
| `static/js/tree.js` | раскладка и отрисовка древа (SVG, без библиотек) |
| `static/js/photo.js` | отметки на фото |

Родство хранится как у GEDCOM-программ: у человека `father` и `mother`, браки — отдельные записи
`Partnership` (с датами, разводом). Циклы в родстве запрещены и в формах, и в YAML.
Фронтенд — шаблоны Django и ванильный JS, без сборки и внешних CDN.

### Двухфакторная аутентификация (на будущее)

Вход уже двухшаговый: после верного пароля `accounts.twofactor.factor_for(user)` решает, нужен ли код.
Чтобы включить, например, TOTP: класс-наследник `SecondFactor` с `verify()` (и `send()` для SMS/почты),
путь к нему в `TWO_FACTOR_METHODS` в настройках, `User.two_factor_method` / `two_factor_secret` у пользователя.
Страница ввода кода (`/accounts/login/verify/`) и логика входа уже готовы.

## Переменные окружения

`DJANGO_SECRET_KEY` (обязателен при `DJANGO_DEBUG=0`), `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`,
`DJANGO_CSRF_TRUSTED_ORIGINS`, `DJANGO_SECURE_COOKIES`, `DATABASE_URL` (без неё — SQLite),
`FAMILY_VAR_DIR`, `DJANGO_STATIC_ROOT`, `MAX_PHOTO_UPLOAD_MB` (40), `MAX_IMPORT_UPLOAD_MB` (300),
`MEDIA_ACCEL_PREFIX` — если задан, файлы отдаёт nginx через `X-Accel-Redirect` (нужен `internal`-location
с доступом к каталогу фото).
