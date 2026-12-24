# Protein

Учебный сайт для ведения дневника питания. Пользователь находит продукт, указывает вес порции и видит калории, белки, жиры и углеводы (КБЖУ) за день или выбранный период.

На защите можно сравнить [качество и скорость поиска](docs/adr/002-search.md) по 50 000 продуктов и [результаты замеров кэша](docs/adr/003-guest-nutrition.md). Для новой порции требуется одна проверка продукта в БД даже при попадании в кэш.

## Документация

- [Открыть макет дневника и отчётов в браузере](docs/prototype.html) · [Сценарии интерфейса](docs/interface.md)
- [Архитектура и ER-диаграмма](docs/architecture.md) · [Начальная схема PostgreSQL](backend/migrations/versions/0001_initial.sql) · [Обоснование решений](docs/adr/001-design.md)
- [Операции API с примерами](docs/api.md) · [OpenAPI 3.1](docs/openapi.json)
- [Требования к первой версии и контрольный сценарий](docs/MVP.md)
- [Источники каталога, лицензии и результаты проверки данных](docs/catalog-research.md)
- [Подготовка каталога, правила обновления и замеры поиска](docs/catalog.md)
- [Хостинг, проверка pg_trgm и запасной вариант поиска](docs/hosting-research.md)
- [Текущий этап и открытые вопросы](docs/CURRENT.md)
- [Утверждённый план из десяти шагов](https://chatgpt.com/space/page_9b63a903f3a481918b2dab3f9a7783e3)

## Что работает

В [дневнике](http://127.0.0.1:8000/diary) выберите дату, найдите продукт, укажите вес и приём пищи. Сайт покажет КБЖУ до сохранения, а затем пересчитает итог дня. Записи можно изменить, перенести на другую дату и удалить. [Публичный поиск](http://127.0.0.1:8000/api/v1/products?q=йогрт) не требует сессии.

Войдите или зарегистрируйтесь в верхней части страницы. При регистрации текущий дневник сохраняется в аккаунте. При входе в существующий аккаунт можно перенести гостевые порции или подтвердить их удаление. Отчёты пока показывают тестовые данные.

Гостевой дневник хранится в PostgreSQL. Используйте один адрес сайта, поскольку localhost и 127.0.0.1 имеют разные cookie. Браузер обычно удаляет сессионную cookie при закрытии, но может восстановить её. Доступ гостя истекает через 24 часа без активности. Вход в аккаунт действует до 24 часов, записи сохраняются после выхода. [Пароли, сессии и перенос](docs/adr/004-accounts.md).

## Запуск в Docker

Нужны Docker с Linux-контейнерами и Compose v2 или новее. Из корня репозитория один раз создайте локальный .env. В PowerShell с Python 3.13 команда ниже создаёт случайный пароль и не перезаписывает существующий файл.

```powershell
py -3.13 -c "from secrets import token_hex; open('.env','x').write('POSTGRES_PASSWORD='+token_hex(24)+'\n')"
docker compose up --build -d --wait
docker compose ps
```

После первого запуска или обновления выборки загрузите каталог. Повторный запуск сохраняет идентификаторы и ревизии неизменённых товаров. Полные архивы USDA для этого не нужны.

```powershell
docker compose exec -T app python -m app.catalog.importer
docker compose exec -T app python -m app.catalog.benchmark
```

Можно также взять [.env.example](.env.example) за основу и самостоятельно задать случайный шестнадцатеричный пароль. Compose читает параметры из .env в корне. Пароль применяется при создании пустого тома. Смена значения в файле не меняет пароль в существующей базе.

- [Сайт](http://127.0.0.1:8000/) · [Дневник](http://127.0.0.1:8000/diary) · [Отчёты](http://127.0.0.1:8000/reports)
- [Проверка соединения](http://127.0.0.1:8000/api/health) возвращает HTTP 200 и db.status = connected либо HTTP 503 и unavailable при ошибке БД.
- [Документация работающего API](http://127.0.0.1:8000/docs) содержит только реализованные операции.
- Порты по умолчанию — APP_PORT=8000 и POSTGRES_PORT=5435 на 127.0.0.1. База и локальная роль называются protein. Для остановки без удаления данных выполните `docker compose stop`.

## Разработка на Windows

Нужны Python 3.13, uv 0.14.0, Node.js 24 и pnpm 11.25.0. Ниже приведены команды для стандартных портов. Если uv уже доступен в PATH, можно использовать команду uv вместо пути к локальному исполняемому файлу.

```powershell
docker compose stop app
docker compose up -d --wait db
# Только при первой настройке, если uv ещё нет
py -3.13 -m pip install --target .tools/uv uv==0.14.0
$uv = (Resolve-Path .tools/uv/bin/uv.exe).Path
$password = ((Get-Content .env | Where-Object { $_ -match '^POSTGRES_PASSWORD=' }) -split '=', 2)[1]
$env:DATABASE_URL = "postgresql://protein:${password}@127.0.0.1:5435/protein"
Set-Location backend
& $uv sync --locked
& $uv run --locked alembic upgrade head
& $uv run --locked uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Во втором терминале из корня запустите Vite. Для запросов /api он использует прокси на 127.0.0.1:8000.

```powershell
Set-Location frontend
pnpm install --frozen-lockfile --ignore-scripts
pnpm dev
```

## Проверки

В терминале backend с настроенными $uv и DATABASE_URL запустите проверки. Включайте PROTEIN_TEST_DB только для локальной тестовой PostgreSQL после применения миграций. Без этого флага интеграционные тесты пропускаются. Тестовые транзакции откатываются.

```powershell
& $uv run --locked ruff check
& $uv run --locked ruff format --check
& $uv run --locked mypy
$env:PROTEIN_TEST_DB = "1"
& $uv run --locked pytest -q
```

Из frontend выполните `pnpm lint`, `pnpm format:check`, `pnpm test` и `pnpm build`. Последняя команда проверяет типы и собирает dist.

## Миграции и публикация

Alembic читает DATABASE_URL из окружения. Поддерживаются схемы postgres, postgresql и postgresql+psycopg. На старте контейнера миграции выполняются перед Uvicorn под транзакционной блокировкой PostgreSQL. Не правьте применённые ревизии. Для отката исходной схемы потребуется резервная копия.

[Checks](.github/workflows/checks.yml) запускает проверки и локальную сборку при push и pull request. [Deploy Protein](.github/workflows/deploy.yml) запускается вручную из основной ветки и после успешных проверок вызывает [sky-deploy](https://github.com/artemiy-top/sky-deploy) с секретом репозитория DEPLOY_KEY. Публикация требует отдельного разрешения. Шлюз передаёт DATABASE_URL при запуске. Образ содержит сборку Vue и Python-сервер с одним портом 8000.
