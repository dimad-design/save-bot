# save-bot → личная библиотека: план реализации

Дата: 2026-12-13
Статус: план согласован в обсуждении, реализация не начата.

## Цель

Я кидаю ссылки и медиа в Telegram-бота (`@savenow4later_bot`) как обычно. После обработки они появляются в приватной веб-апке на Vercel. Её удобно открывать с телефона: всё разложено по типам и тегам, есть быстрый поиск, удаление и архив. Агент (Claude через MCP) может искать в библиотеке и видеть журнал «что пришло / что ушло».

## Ключевые решения

- **Бот не обязан работать 24/7.** Обработка идёт на Mac, когда он в сети. Но сообщения не должны теряться: Telegram хранит неполученные апдейты для бота около 24 часов, поэтому нужна «ловушка» в облаке.
- **Тяжёлая обработка остаётся на Mac**: ffmpeg, yt-dlp, адаптеры Instagram/Pinterest/Twitter и т. д. С домашнего IP эти сайты блокируют реже, чем с дата-центров.
- **Данные живут в облаке**: метаданные в Postgres (Neon + pgvector), медиа в Cloudflare R2 (уже так). Веб-апка и агент работают, даже когда Mac спит.
- **Веб-апка приватная, только для меня.** Это Telegram Mini App с проверкой подписи `initData` токеном бота и allowlist моего Telegram ID. В обычном браузере — Telegram Login Widget с той же проверкой и httpOnly-cookie.
- **Удаление мягкое**: `deleted_at` с возможностью отмены. Физически файлы из R2 стираются через 30 дней. Архив и удаление — разные действия.
- **Всё на бесплатных тарифах**: Neon Free, Cloudflare R2/Workers/D1/Workers AI (free), Vercel Hobby. Платим только за DeepSeek API, а это доли цента.
- **LLM — DeepSeek API** (уже есть ключ): совместим с OpenAI, клиент `openai` с `base_url="https://api.deepseek.com"`. Вызывается на Mac при синхронизации.
- **Поиск**: на старте полнотекстовый поиск Postgres (`tsvector`, конфиги `russian` + `simple`) плюс `pg_trgm`, без векторов. Позже — поиск по смыслу через **Cloudflare Workers AI** (`@cf/baai/bge-m3`, мультиязычная, 1024 dim). Одна и та же модель вызывается с Mac для записей и с Vercel/MCP для запросов, поэтому работает, даже когда Mac спит. Локальная модель на Mac для поиска не подходит.
- **Категории**: 5–7 фиксированных типов (repo, inspiration, tool, article, video, read-later) плюс свободные теги от LLM. Мой `#хэштег` или комментарий в сообщении важнее выбора LLM.

## Текущее состояние (на 2026-12-13)

- Код лежит только локально в `~/Documents/Projects/save-bot`, **git не инициализирован**.
- Python-монолит: FastAPI + aiogram 3.x (long-polling, `MemoryStorage`), `APP_MODE=all|api|bot`.
- Пайплайн ingest: `SourceAdapter` → `RawItem` → `StorageProvider` → `Repository`. Десять адаптеров (instagram, pinterest, twitter, linkedin, dribbble, cosmos, social/yt-dlp, direct_url, generic_web, telegram).
- Хранилище: `S3StorageProvider` → R2, бакет `save-bot-media`, ключи `{user_id}/{item_id}/{filename}`, presigned URL.
- БД: SQLAlchemy 2.0 async + aiosqlite, `data/library.db` (213 записей, последняя от 2026-11-06). Модели: `User`, `Item`, `Collection`, `Tag`, `item_collections`, `item_tags`.
- API `/api/v1` (items, collections, stats, auth) и встроенная галерея `web.py`. `DEV_MODE=true`.
- В `docker-compose.yml` описаны redis и postgres (pgvector), но в коде они не используются. `asyncpg` нет в requirements.
- Бот сейчас не запущен. Сообщения, отправленные после 2026-11-06, скорее всего потеряны.

## Целевая архитектура

```
Telegram ──webhook──► Cloudflare Worker (ловушка)
                          │  проверка Telegram ID, сырой Update JSON → D1
                          ▼
                    D1: очередь апдейтов
                          ▲  pull / ack
Mac (launchd): APP_MODE=sync
   └─ dp.feed_update() → существующие хендлеры и адаптеры
   └─ ffmpeg, yt-dlp, DeepSeek-теги/summary, (позже) embeddings через Workers AI
   └─ пишет в Neon Postgres, медиа в R2
   └─ purge из R2 удалённых > 30 дней

Neon Postgres (pgvector) ◄── Vercel: Next.js Mini App (чтение, поиск, архив, удаление)
R2 (приватный)           ◄── Vercel: presigned URL
                         ◄── Vercel: MCP-эндпоинт для агента (Bearer-токен)
Cloudflare Workers AI (bge-m3) ◄── Mac (записи) и Vercel/MCP (запросы) — этап 4b
```

## Этапы

### Этап 0. Страховка
- [ ] Сделать копию `data/library.db` вне проекта.
- [ ] `git init`, `.gitignore` (`.env`, `data/`, `__pycache__`, temp), приватный репозиторий на GitHub.
- [ ] Проверить чат с ботом и переслать заново всё, что отправлялось после 2026-11-06.

### Этап 1. База в облако (Neon Postgres + pgvector)
- [ ] Создать проект в Neon (регион EU), включить `vector`.
- [ ] Добавить `asyncpg` (и `pgvector`) в requirements, `DATABASE_URL` в `.env`.
- [ ] Подключить Alembic (если его нет) и сделать начальную миграцию по текущим моделям.
- [ ] Новые поля в `Item`: `deleted_at`, `archived_at`, `item_type` (фиксированный тип), `title`, `summary`, `search_tsv tsvector` (generated: title + summary + теги + url + текст сообщения, GIN-индекс), `embedding vector(1024)` (nullable, заполняется на этапе 4b).
- [ ] Расширения: `pg_trgm` (триграммы, GIN-индекс на title/url) и `vector`.
- [ ] Новая таблица `events`: `id`, `item_id`, `action` (added / updated / archived / unarchived / deleted / restored / purged), `source` (bot / web / sync / agent), `payload` JSON, `created_at`. Журнал только дописывается, записи из него не удаляются.
- [ ] Скрипт переноса SQLite → Postgres для всех таблиц. Для каждой существующей записи создать событие `added` с исходной датой.
- [ ] Проверить: количество записей совпадает (213), presigned URL на медиа открываются.

### Этап 2. Ловушка на Cloudflare Worker
- [ ] Worker с маршрутом `POST /tg/<secret>` для webhook. Проверять заголовок `X-Telegram-Bot-Api-Secret-Token`.
- [ ] Отбрасывать апдейты не от моего Telegram ID.
- [ ] D1-таблица `updates`: `update_id` (PK), `json`, `received_at`, `acked_at`.
- [ ] `GET /pending` и `POST /ack` по Bearer-токену для Mac.
- [ ] Медиа в Worker **не скачивать**: `file_id` остаётся валидным, Mac получит файл через `getFile` (лимит Bot API — 20 МБ).
- [ ] `setWebhook` на Worker, с `secret_token`.
- [ ] Опционально: Worker сразу отвечает «принято, обработаю, когда Mac будет онлайн».

### Этап 3. Режим синхронизации на Mac
- [ ] Новый `APP_MODE=sync`: забрать `/pending`, для каждого апдейта вызвать `await dp.feed_update(bot, Update(**json))`, затем `ack`.
- [ ] Хендлеры, адаптеры и инлайн-кнопки коллекций остаются как есть. Ответы бота просто приходят с задержкой.
- [ ] Идемпотентность: не создавать дубль, если `update_id` уже обработан (хранить последний обработанный `update_id` или проверять по `events`).
- [ ] После сохранения писать событие `added`.
- [ ] Команда `/del` (ответом на своё сообщение): мягкое удаление и событие `deleted`.
- [ ] launchd-агент: запуск при входе в систему и каждые 15–30 минут. Логи в `data/logs/`.
- [ ] Выключить `DEV_MODE`, FastAPI наружу не публиковать.

### Этап 4. Обогащение
- [ ] После ingest: метаданные (OG-теги; для GitHub — API: описание, язык, звёзды, topics).
- [ ] DeepSeek (`deepseek-chat`, JSON-ответ): `title`, `summary`, `item_type`, 3–5 тегов. Хэштеги из сообщения важнее LLM. Ключ `DEEPSEEK_API_KEY` в `.env`.
- [ ] Разовый backfill DeepSeek для старых 213 записей.

### Этап 4b. Поиск по смыслу (после того, как заработает этап 5)
- [ ] Cloudflare Workers AI, модель `@cf/baai/bge-m3` (1024 dim), REST API с API-токеном.
- [ ] Mac: embedding от title + summary + тегов + текста сообщения → `Item.embedding`, плюс backfill для старых записей.
- [ ] Vercel/MCP: embedding запроса той же моделью, гибридный поиск (вектор + `tsvector`), ранжирование по сумме скоров.
- [ ] Следить за бесплатным дневным лимитом Workers AI (одному пользователю его хватает с запасом).
- [ ] Purge: файлы в R2 у записей с `deleted_at` старше 30 дней стираются, в журнал пишется `purged`. Сама запись (URL, заголовок) остаётся.

### Этап 5. Веб-апка на Vercel (Next.js, PWA + Telegram Mini App)
- [ ] Next.js (App Router), прямое подключение к Neon (serverless driver), R2 через S3 SDK.
- [ ] Авторизация: проверка `initData` (HMAC с токеном бота) плюс allowlist Telegram ID. Login Widget для браузера, httpOnly-cookie.
- [ ] Middleware закрывает **все** маршруты, включая `/api`. Бакет R2 приватный, только presigned URL с коротким TTL.
- [ ] Экраны: лента (по умолчанию новые), поиск (на старте `tsvector` + `pg_trgm`, после этапа 4b — гибридный), фильтры-чипы по типам и тегам, карточка записи.
- [ ] Действия: архив / из архива, удалить (мягко, с «Отменить»), правка тегов и типа. Каждое действие пишет событие в `events` с `source=web`.
- [ ] Кнопка «Открыть библиотеку» в боте (Mini App, `web_app` button / menu button).
- [ ] Mobile-first, тёмная тема, медиа-превью в сетке для inspiration.

### Этап 6. MCP для агента
- [ ] MCP-эндпоинт на том же Vercel-проекте, доступ по Bearer-токену из env.
- [ ] Инструменты: `search(query, type?, tags?, limit)`, `get(id)`, `recent(limit)`, `changes_since(timestamp)` (из `events`), опционально `archive` / `delete`.
- [ ] Удалённые записи по умолчанию не попадают в `search`, но видны в `changes_since`.
- [ ] Подключить в Claude как кастомный коннектор.

## Что не трогаем
- Apple-авторизацию, link-token, мультипользовательность (`User`, `linked_account_id`): оставить как есть, в новой апке не использовать.
- `web.py` можно удалить, когда заработает Vercel-апка.
- Redis из docker-compose пока не нужен.

## Открытые вопросы
- Нужна ли правка тегов из бота или только из апки.
- Срок хранения удалённых до purge: 30 дней по умолчанию.
- Нужен ли экспорт каталога (JSON/Markdown) помимо MCP.

## Порядок старта новой сессии
Начать с этапов 0 и 1: после них данные уже в облаке и под git, остальное можно делать постепенно.
