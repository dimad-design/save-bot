# Save & Content Library Bot 🎬📦

Полнофункциональный Telegram-бот для захвата и организации медиаконтента (Instagram, TikTok, YouTube Shorts, X/Twitter, Pinterest, Telegram Files) и построения персональной медиатеки.

Бот спроектирован как точка захвата (**Ingest Surface**) облачной платформы [content-library-architecture.md](content-library-architecture.md) с автоматической выгрузкой в файловое хранилище (локальный диск или Cloudflare R2 / S3), базой метаданных (SQLAlchemy 2.0 async + SQLite/Postgres) и поддержкой привязки к iOS-приложению.

---

## 🚀 Возможности

1. **Быстрый даунлоадер (UX `@saveasbot`):**
   - Отправка ссылки на **Instagram** (Reels, видео, карусели, фото).
   - Отправка ссылки на **TikTok** (видео без водяных знаков).
   - Ссылки на **YouTube Shorts**, **X (Twitter)**, **Pinterest**.
   - Мгновенная отправка готового видео/фото обратно в чат.

2. **Персональная медиатека:**
   - Сохранение файлов в постоянное хранилище (`./data/media` или Cloudflare R2).
   - Прямая загрузка несжатых фото, видео, аудио и документов из Telegram.
   - Поддержка пересылки сообщений (`Forward`) с сохранением источника.

3. **Организация и коллекции:**
   - Раскладка по папкам через инлайн-кнопки `[📁 В коллекцию]`.
   - Создание новых коллекций прямо в чате на лету.
   - Просмотр сохранённого по команде `/library` с пагинацией.
   - Просмотр списка коллекций по команде `/collections`.
   - Статистика по типам и объему контента по команде `/stats`.

4. **Связка с iOS-приложением (Cross-Platform Sync):**
   - Поддержка дип-линк токенов (`/start <token>`), связывающих аккаунт Telegram с аккаунтом пользователя в приложении.

---

## 🛠 Технологический стек

* **Python 3.11+**
* **aiogram 3.x** (FSM, Routers, Middlewares)
* **yt-dlp** (ядро извлечения медиа)
* **SQLAlchemy 2.0 (async)** + **aiosqlite** / **asyncpg**
* **Cloudflare R2 / S3** + **Local Storage Provider**
* **Loguru** (структурное логирование)
* **Docker & Docker Compose**

---

## ⚡ Быстрый старт (Локально)

### 1. Клонирование и виртуальное окружение
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Настройка окружения
Файл `.env` уже сконфигурирован с вашим токеном:
```env
BOT_TOKEN=8636373560:AAFoqwhawcgNGYK3X8dzistmYersQ3BL1b0
STORAGE_BACKEND=local
DATABASE_URL=sqlite+aiosqlite:///./data/library.db
SEND_MEDIA_TO_CHAT=true
```

### 3. Запуск тестов
```bash
./.venv/bin/pytest -v
```

### 4. Запуск бота
```bash
./.venv/bin/python -m app.main
```

---

## 🐳 Запуск через Docker Compose

Для продакшена с PostgreSQL (pgvector) и Redis:

```bash
docker compose up -d --build
```

Логи бота:
```bash
docker compose logs -f bot
```

---

## 📂 Структура проекта

```
save-bot/
├── app/
│   ├── config.py              # Pydantic Settings (.env, токен, пути)
│   ├── main.py                # Точка входа: запуск бота и диспетчера
│   ├── bot/                   # Слой aiogram 3.x
│   │   ├── keyboards/         # Инлайн-кнопки
│   │   ├── middlewares/       # Сессии БД и авто-регистрация пользователей
│   │   └── handlers/          # Обработчики: commands, links, media, callbacks
│   ├── db/                    # База данных
│   │   ├── base.py            # Async engine, sessionmaker, init_db
│   │   ├── models.py          # User, Item, Collection, Tag
│   │   └── repository.py      # CRUD операции
│   ├── ingest/                # Модульный Ingest Pipeline
│   │   ├── base.py            # SourceAdapter, RawItem, IngestInput
│   │   ├── manager.py         # Маршрутизатор по адаптерам
│   │   └── adapters/          # social (yt-dlp), telegram, direct_url
│   └── storage/               # Слой хранения файлов
│       ├── base.py            # Интерфейс StorageProvider
│       ├── local.py           # Локальный диск
│       └── s3.py              # Cloudflare R2 / AWS S3
├── tests/                     # Модульные и интеграционные тесты
├── Dockerfile                 # Multi-stage образ с ffmpeg
├── docker-compose.yml         # Сервисы bot, redis, postgres
└── requirements.txt           # Зависимости проекта
```
