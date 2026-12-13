# save-bot → личная библиотека: план реализации

Дата: 2026-12-13
Статус: код и тесты для этапов 0–6 реализованы локально (см. `DEPLOY.md`); остались шаги облачной настройки и деплоя (Neon, Cloudflare Worker, Vercel, backfill).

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

- Код в git, приватный репозиторий `dimad-design/save-bot` на GitHub.
- Python-монолит: FastAPI + aiogram 3.x (long-polling, `MemoryStorage`), `APP_MODE=all|api|bot`.
- Пайплайн ingest: `SourceAdapter` → `RawItem` → `StorageProvider` → `Repository`. Десять адаптеров (instagram, pinterest, twitter, linkedin, dribbble, cosmos, social/yt-dlp, direct_url, generic_web, telegram).
- Хранилище: `S3StorageProvider` → R2, бакет `save-bot-media`, ключи `{user_id}/{item_id}/{filename}`, presigned URL.
- БД: Neon Postgres (213 записей перенесены из `data/library.db`, последняя от 2026-11-06); SQLite оставлена как резервная копия. Модели: `User`, `Item`, `Collection`, `Tag`, `item_collections`, `item_tags`.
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
- [x] Сделать копию `data/library.db` вне проекта (`~/Backups/save-bot/library-2026-12-13.db`).
- [x] `git init`, `.gitignore` (`.env`, `data/`, `__pycache__`, `temp/`, `node_modules/`, `.next/`, `.wrangler/`).
- [x] Создать приватный репозиторий на GitHub и запушить: `dimad-design/save-bot`.
- [~] ~~Переслать заново всё, что отправлялось после 2026-11-06~~ — не нужно: важно, чтобы работало с текущего момента.

### Этап 1. База в облако (Neon Postgres + pgvector)
- [x] Создать проект в Neon (AWS eu-central-1), `DATABASE_URL` в `.env`; `vector` и `pg_trgm` включает миграция.
- [x] Добавить `asyncpg` и `pgvector` (плюс `alembic`, `openai`, `beautifulsoup4`) в `requirements.txt`, обновить `.env.example`.
- [x] Подключить Alembic и сделать начальную миграцию `alembic/versions/0001_initial_schema.py` по моделям.
- [x] Новые поля в `Item`: `deleted_at`, `archived_at`, `item_type` (фиксированный тип), `title`, `summary`, `tags_text`, `search_tsv tsvector` (generated: title + summary + теги + url + текст сообщения, GIN-индекс), `embedding vector(1024)` (nullable, заполняется на этапе 4b).
- [x] Расширения в миграции: `pg_trgm` (триграммы, GIN-индекс на title/url) и `vector` (HNSW-индекс на `embedding`).
- [x] Новая таблица `events`: `id`, `item_id`, `action` (added / updated / archived / unarchived / deleted / restored / purged), `source` (bot / web / sync / agent), `payload` JSON, `created_at`. Журнал только дописывается, записи из него не удаляются.
- [x] Скрипт переноса SQLite → Postgres (`scripts/migrate_sqlite_to_postgres.py`) для всех таблиц с созданием события `added` с исходной датой.
- [x] Применить `alembic upgrade head`, запустить `scripts/migrate_sqlite_to_postgres.py` и проверить: 213/213 записей, все 213 файлов есть в R2 (9 старых Instagram-файлов от 2026-09-06 лежали только локально — догружены).

### Этап 2. Ловушка на Cloudflare Worker
- [x] Worker (`worker/src/index.ts`) с маршрутом `POST /tg/<secret>` для webhook и проверкой заголовка `X-Telegram-Bot-Api-Secret-Token`.
- [x] Отбрасывать апдейты не от моего Telegram ID (`ALLOWED_TELEGRAM_ID`).
- [x] D1-таблица `updates` (`worker/migrations/0001_init.sql`): `update_id` (PK), `json`, `received_at`, `acked_at`.
- [x] `GET /pending` и `POST /ack` по Bearer-токену (`SYNC_AUTH_TOKEN`) для Mac.
- [x] Медиа в Worker **не скачивать**: `file_id` остаётся валидным, Mac получит файл через `getFile` (лимит Bot API — 20 МБ).
- [x] Опциональный мгновенный ответ Worker (`INSTANT_REPLY=true` + `BOT_TOKEN`).
- [x] Задеплоить Worker в Cloudflare и выполнить `setWebhook`: `https://save-bot-trap.savebot-cd163d.workers.dev`, D1 `save-bot-updates` (weur). Проверено: сообщение из Telegram попадает в очередь.

### Этап 3. Режим синхронизации на Mac
- [x] Новый `APP_MODE=sync` (`app/sync/runner.py`, `app/main.py`): забрать `/pending`, для каждого апдейта вызвать `await dp.feed_update(bot, Update.model_validate(json))`, затем `ack`.
- [x] Хендлеры, адаптеры и инлайн-кнопки коллекций сохранены; ответы бота приходят при синке.
- [x] Идемпотентность: таблица `processed_updates` предотвращает дубли при повторной обработке `update_id`.
- [x] После сохранения писать событие `added` (`app/bot/handlers/links.py`, `app/bot/handlers/media.py`).
- [x] Команда `/del` (ответом на сообщение) и кнопка удаления: мягкое удаление (`deleted_at`) и событие `deleted`.
- [x] Конфиг `launchd`-агента (`scripts/com.savebot.sync.plist.template` + `scripts/install_launchd.sh`): запуск при входе и каждые 15 минут, логи в `data/logs/`.
- [x] Выключить `DEV_MODE` по умолчанию (`DEV_MODE=false`, `APP_MODE=sync` в `app/config.py` и `.env.example`).
- [x] Установить `launchd`-агент на Mac (`./scripts/install_launchd.sh`): `com.savebot.sync`, каждые 15 минут. Проверено: ссылка из Telegram прошла Worker → sync → Neon + R2.

### Этап 4. Обогащение
- [x] После ingest: метаданные (`app/enrich/metadata.py` — OG-теги; для GitHub — API: описание, язык, звёзды, topics).
- [x] DeepSeek (`app/enrich/llm.py`, `deepseek-chat`, JSON-ответ): `title`, `summary`, `item_type`, 3–5 тегов. Хэштеги и комментарий пользователя важнее LLM.
- [x] Скрипт разового backfill (`scripts/backfill_enrichment.py`).
- [x] Добавить `DEEPSEEK_API_KEY` в `.env` и прогнать разовый backfill: после склейки каруселей (`scripts/regroup_items.py`, 218 → 132) обогащены все старые записи.

### Этап 4b. Поиск по смыслу (после того, как заработает этап 5)
- [x] Cloudflare Workers AI (`app/enrich/embeddings.py`), модель `@cf/baai/bge-m3` (1024 dim), REST API с API-токеном.
- [x] Mac: embedding от title + summary + тегов + описания → `Item.embedding`, поддержка `--embeddings-only` в `scripts/backfill_enrichment.py`.
- [x] Vercel/MCP (`web/src/lib/search.ts`): embedding запроса той же моделью, гибридный поиск (вектор + `tsvector` + `pg_trgm`), ранжирование по сумме скоров.
- [x] Purge (`app/sync/purge.py`): файлы в R2 у записей с `deleted_at` старше 30 дней стираются, в журнал пишется `purged`, сама запись (URL, заголовок) остаётся.
- [ ] Добавить `CF_ACCOUNT_ID` и `CF_AI_TOKEN` в `.env` / Vercel и запустить backfill эмбеддингов.

### Этап 5. Веб-апка на Vercel (Next.js, PWA + Telegram Mini App)
- [x] Next.js App Router (`web/`), прямое подключение к Neon (`@neondatabase/serverless`), R2 через S3 SDK (`@aws-sdk/client-s3` + presigner).
- [x] Авторизация (`web/src/lib/auth.ts`, `/api/auth/*`): проверка `initData` (HMAC с токеном бота) + allowlist Telegram ID; Login Widget для браузера, `httpOnly`-cookie.
- [x] Middleware (`web/src/middleware.ts`) закрывает **все** маршруты, включая `/api`. Бакет R2 приватный, только presigned URL с коротким TTL (15 мин).
- [x] Экраны (`web/src/components/LibraryApp.tsx`): лента (новые сверху), поиск (`tsvector` + `pg_trgm` / гибридный), фильтры-чипы по типам и тегам, карточка записи.
- [x] Действия: архив / из архива, мягкое удаление с «Отменить» (`/api/items/[id]/restore`), правка тегов и типа; каждое действие пишет событие в `events` с `source=web`.
- [x] Кнопка «Открыть библиотеку» в боте (`web_app` кнопка в `/start`, `/library` и menu button через `WEBAPP_URL`).
- [x] Mobile-first, тёмная тема, PWA-манифест, медиа-превью в сетке для inspiration.
- [x] Задеплоить `web/` на Vercel (проект `save-bot-web`, https://save-bot-web.vercel.app, деплой из CLI из корня репо: `npx vercel deploy --prod`, Root Directory проекта = `web`), env-переменные заполнены, `WEBAPP_URL` в `.env`, кнопка меню бота «Библиотека» ведёт на сайт.
- [x] Вход из обычного браузера: в @BotFather `/setdomain` → `save-bot-web.vercel.app` (без этого Login Widget не покажется; Mini App в Telegram работает и так).
- [ ] Смысловой поиск на Vercel: завести `CF_ACCOUNT_ID` и `CF_AI_TOKEN` (Workers AI), сейчас работает полнотекстовый.
- [x] Автодеплой: репо подключено к Vercel, каждый push в `main` выкладывает сайт (Root Directory = `web`).
- [x] Иконки и манифест — можно поставить на домашний экран.

### Этап 6. MCP для агента
- [x] MCP-эндпоинт `web/src/app/api/mcp/route.ts` на том же Vercel-проекте, доступ по Bearer-токену (`MCP_BEARER_TOKEN`).
- [x] Инструменты: `search(query, type?, tags?, limit)`, `get(id)`, `recent(limit)`, `changes_since(timestamp)` (из `events`), `archive`, `delete`.
- [x] Удалённые записи по умолчанию не попадают в `search`, но видны в `changes_since`.
- [ ] Подключить `https://save-bot-web.vercel.app/api/mcp` в Claude как кастомный коннектор (токен — `MCP_BEARER_TOKEN` в `.env`, на Vercel уже задан и проверен).

### Этап 7. Разбор сообщений и полки (UX, решено 2026-12-13)
Принцип: делаем самый простой вариант, правим, когда увидим в работе.

Сделано на Mac (2026-12-13):
- [x] Таблица `captures`, поля `items.capture_id`, `url_key`, `needs_review`, `storage_key` nullable; старые типы переведены в полки (миграция `0002`).
- [x] Разборщик `app/capture/processor.py`: ссылка → 1 ресурс (og:image как превью, страница не скрейпится); медиа-пост → 1 запись `media` с галереей; пересланная подборка / пост LinkedIn или X → DeepSeek извлекает ресурсы и промпты; шум (каналы, профили) отбрасывается; повторный URL не дублируется.
- [x] Один обработчик `app/bot/handlers/capture.py` вместо `links.py` и `media.py`; ответ бота: карточка или «Разложил: …» + [🗂 Полка] / [✏️ Исправить].
- [x] Альбомы из Telegram склеиваются в одну запись.
- [x] Старые карусели склеены `scripts/regroup_items.py` (лишние строки помечены удалёнными с `merged_into`, файлы перенесены в галерею).
- [x] Веб-апка: галерея (`meta_info.gallery`), метка и полка «Проверить» (`needs_review`), лента «Новое» по `captures`.
- [ ] Старые посты LinkedIn (67 шт.) не разбирались на ресурсы — только переклассифицированы.

**Захват → ресурсы.** Одно сообщение (ссылка, пост LinkedIn/Instagram, пересланная подборка из Telegram) = один захват (`captures`: исходный текст, автор/канал, ссылка, дата). Агент извлекает из него N ресурсов (`items.capture_id`), каждый со своим типом. Картинки со страницы — превью ресурса, а не отдельные записи (сейчас ссылка на GitHub с 5 картинками даёт 5 записей — исправить).

**Полки** (тип ресурса, «что это»):
- Репо — код, который не скилл и не компонент
- Скиллы — agent skills, плагины, MCP-серверы
- Промпты — текст промпта, часто прямо из поста, без ссылки
- Компоненты — UI-библиотеки и отдельные компоненты (фильтр: библиотека / компонент)
- Ресурсы — сайты, сервисы, инструменты
- Медиа — картинки и видео в одной полке
- Читать — статьи, посты, треды

**Правила разбора.** Специфичное важнее общего: репо со скиллом → Скиллы, с UI-компонентом → Компоненты. Промпты из текста подборки — отдельные записи. Хэштег / комментарий пользователя важнее LLM. Повторный URL не создаёт новую запись, а добавляет источник к существующей.

**Темы** («про что») — теги от LLM, чипы-фильтры внутри любой полки. Это вторая ось, папок нет.

**Навигация (mobile).** Нижние вкладки: Главная (сетка полок со счётчиками и превью), Поиск (сквозной, результаты по полкам), Новое (лента захватов: «Разложено: 3 репо · 1 скилл», метка «Проверить» при низкой уверенности, правка типа). Отдельной вкладки «Подборки» нет: у ресурса ссылка «из подборки…».

**Карточки.** Одна базовая (превью, заголовок, мета, теги, источник) с вариантами слотов: команда установки (Скиллы), «Скопировать» (Промпты), превью/gif + фреймворк (Компоненты), язык и ★ (Репо), masonry (Медиа).

**Бот.** Ответ после разбора: «Разложил: 3 репо, 2 ресурса» + кнопки [Открыть] [Исправить]. Архив = «использовал / неактуально».

### Этап 8. Рестайл веб-апки по дизайн-системе
Дизайн-система Save Library по мотивам Cosmos: [артефакт](https://claude.ai/artifact/WbKijWiiwk3JFcBXx14nHU). Тёмная тема основная, светлая вторая. Почти бесцветный интерфейс, единственный акцент — синяя точка `signal`, одна главная кнопка на экран.
- [x] Токены в коде: CSS-переменные в `web/src/app/globals.css` (тёмная тема через `.dark`), алиасы в `web/tailwind.config.ts` (`bg-bg`, `bg-panel`, `bg-fill`, `text-ink-*`, `rounded-pill`, `shadow-pop`, `text-display` и др.). DS-токен `surface` в Tailwind называется `panel`: имя `surface` занято старой палитрой.
- [x] Подключить Inter через `next/font` (с кириллицей) в `web/src/app/layout.tsx`, прописать в `--font-sans`.
- [x] `LibraryApp.tsx` заменён экранами `/`, `/shelf/[id]`, `/search`, `/new`: стеклянная верхняя панель с поиском-таблеткой, чипы-таблетки для типов и тегов, masonry-сетка с почти квадратными плитками (`radius-xs`) без подписей для медиа.
- [x] Карточка записи — нижняя шторка (Sheet) с действиями списком (ActionList): тип, теги, архив, удаление; удаление через Dialog.
- [x] Тост «Отменить» — таблетка цвета `primary`; пустые состояния (EmptyState) и скелетоны (Skeleton) при загрузке.
- [x] Страница входа `web/src/app/login/page.tsx` на тех же токенах.
- [x] Иконки lucide-react со stroke 1.75; движение 160 мс `cubic-bezier(.2,.8,.2,1)`, учитывать `prefers-reduced-motion`.
- [x] Нижняя навигация-капсула (BottomNav) Главная / Поиск / Новое, карточки полок (CollectionCard), лента захватов (ListRow).
- [x] Убрать старую палитру `surface.*` и zinc/indigo-классы, когда все экраны переедут.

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
