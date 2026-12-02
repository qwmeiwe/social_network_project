# Круг — микросоциальная сеть

Микроблогинг-приложение состоит из двух сервисов:

- **Identity Service** на Django: регистрация, безопасное хэширование паролей, JWT и роли `user` / `admin`.
- **Content Service** на Flask и SQLAlchemy: хронологическая лента, посты и репосты, комментарии, лайки и закладки.

Данные пользователей и контента хранятся отдельно. SQLite используется по умолчанию для локальной работы; PostgreSQL настраивается переменными окружения. API-ошибки обоих сервисов имеют форму `{"error":{"code":"...","message":"...","details":[]}}`. Контракты описаны в [docs/api.md](./docs/api.md) и [openapi.yaml](./openapi.yaml).

## Структура проекта

```text
frontend/                       Шаблоны и браузерные CSS/JS
  templates/
  static/
content_service/                Flask API, SQLAlchemy и база контента
identity_service/               Django API, пользователи и база аккаунтов
tests/                          Unit- и API-тесты
docs/                           API-контракт и инструкции
openapi.yaml                    OpenAPI спецификация
```

Файлы SQLite создаются локально и не публикуются в Git: `content_service/content.sqlite3` и `identity_service/identity.sqlite3`. Отдельный сервер базы данных для стандартного запуска не нужен.

## Тестирование и запуск

Требуется Python 3.10+.

### Подготовка, пока доступен интернет (Windows)

Из корня репозитория:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip download -r requirements.txt -d wheelhouse
```

Скопируйте сам репозиторий и папку `wheelhouse` на компьютер/диск, который будет доступен без интернета. Виртуальное окружение `.venv` обычно нельзя переносить между компьютерами; на целевом компьютере создайте его заново и установите зависимости из локального wheelhouse:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --no-index --find-links wheelhouse -r requirements.txt
```

### Настройка и запуск в локальной сети

Откройте PowerShell в корне проекта. Один раз создайте локальный `.env` и сгенерируйте ключи:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
$jwtSecret = python -c "import secrets; print(secrets.token_urlsafe(48))"
$djangoSecret = python -c "import secrets; print(secrets.token_urlsafe(48))"
$settings = Get-Content .env -Raw
$settings = [regex]::Replace($settings, '(?m)^JWT_SECRET_KEY=.*$', "JWT_SECRET_KEY=$jwtSecret")
$settings = [regex]::Replace($settings, '(?m)^DJANGO_SECRET_KEY=.*$', "DJANGO_SECRET_KEY=$djangoSecret")
$settings = [regex]::Replace($settings, '(?m)^ALLOWED_HOSTS=.*$', 'ALLOWED_HOSTS=*')
Set-Content .env $settings -Encoding utf8
```

`ALLOWED_HOSTS=*` используется только для локального dev-сервера в доверенной сети; не применяйте такой wildcard в production. При подключении к сети без интернета проверьте, что Wi‑Fi роутер/точка доступа соединяет устройства друг с другом.

Запускайте команды **из корня проекта** в двух отдельных PowerShell-окнах.

**Окно 1 — создать/обновить базу пользователей и запустить Identity API:**

```powershell
.\.venv\Scripts\Activate.ps1
python identity_service\manage.py migrate
python identity_service\manage.py runserver 0.0.0.0:8000
```

`migrate` создаёт или обновляет файл `identity_service\identity.sqlite3`; это SQLite, сервер БД запускать отдельно не требуется.

**Окно 2 — создать базу контента и запустить сайт/API:**

```powershell
.\.venv\Scripts\Activate.ps1
python -m flask --app content_service.app init-db
python -m content_service.app
```

Content Service использует SQLite-файл `content_service\content.sqlite3`; команда `init-db` подготавливает таблицы, а сервер слушает все сетевые интерфейсы.

На компьютере откройте `http://127.0.0.1:5000/`. Для других устройств выполните `ipconfig`, найдите IPv4 именно активного Wi‑Fi адаптера (не VMware), и откройте `http://<этот-IPv4>:5000/`. Адрес может меняться при подключении к другой сети. Проверки серверов: `http://<этот-IPv4>:5000/health` и `http://<этот-IPv4>:8000/health`.

Если устройства не подключаются, откройте PowerShell **от имени администратора** и добавьте ограниченное правило входящего трафика только из локальной подсети:

```powershell
New-NetFirewallRule -DisplayName "Krug LAN web and API" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 5000,8000 -RemoteAddress LocalSubnet -Profile Any
```

Не отключайте Firewall и не пробрасывайте порты на роутере в интернет. После регистрации обычного пользователя можно назначить администратором: `python identity_service\manage.py promote_user --email user@example.com`; команда также задаёт клан 👽. После повышения роли нужно выйти и снова войти.

### PostgreSQL

PostgreSQL необязателен: для локальной/офлайн сети используйте SQLite, никаких служб БД запускать не надо. Для PostgreSQL задайте `DATABASE_URL` для Content Service и `IDENTITY_DATABASE_URL` для Identity Service, например:

```text
DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/content_service_db
IDENTITY_DATABASE_URL=postgresql://user:password@localhost:5432/identity_service_db
```

Затем примените миграции Django и инициализируйте Content Service командой `python -m flask --app content_service.app init-db` (или запустите приложение, которое создаст схему).

### Тесты и покрытие

```powershell
python -m pytest --cov=content_service --cov=identity_service.identity_service --cov-report=term-missing
```

Набор включает модульные проверки бизнес-валидации и интеграционные HTTP-запросы к Flask- и Django-клиентам; каждая API-проверка использует тестовую SQLite-базу и изолированные данные. Последнее измерение покрытия серверной части: **83%**. Это агрегатный показатель `pytest-cov`, а не обещание полного покрытия каждой ветки.

## Основные API

**Identity Service** (`http://127.0.0.1:8000`): `POST /auth/register`, `POST /auth/login`, `GET /auth/me`, `GET /profiles/{id}`, `GET /users/{id}`, `GET /admin/users`.

**Content Service** (`http://127.0.0.1:5000`): `GET/POST /posts`, `GET/PUT/PATCH/DELETE /posts/{id}`, `POST/DELETE /posts/{id}/likes`, `POST/DELETE /posts/{id}/bookmarks`, `GET /bookmarks`, `GET/POST /posts/{id}/comments`, `POST/DELETE /comments/{id}/likes`, `POST /posts/{id}/repost`.

Откройте http://127.0.0.1:5000/ для веб-приложения. В интерфейсе доступны регистрация и вход, личные страницы пользователей с их публикациями и репостами, общая и отфильтрованная лента, клановая лента администратора-инопланетянина (вступить в этот клан через регистрацию нельзя), создание/изменение/удаление постов, комментарии, лайки, закладки и список участников для администратора.

Для просмотра ленты, публикаций и комментариев нужен вход в аккаунт; Content API требует токен для этих запросов. Запись поста ограничена 280 символами, обязательный клановый эмодзи — непустой строкой длиной до 10 символов. Автор поста определяется JWT и сверяется с переданным `author_id`; клиент не может подменить автора или клан. Владелец может редактировать и удалять свой пост; администратор может удалять посты других участников, но не редактировать их.
