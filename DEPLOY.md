# Deployment & Cloud Setup Guide

All local code, migrations, Worker, Mac sync runner, Next.js Mini App, and MCP server are ready. Follow these steps to connect the cloud services (all on free tiers):

## 1. GitHub Private Repo (Stage 0)
```bash
gh repo create save-bot --private --source=. --remote=origin --push
```
SQLite backup is already saved outside the project at `~/Backups/save-bot/library-2026-12-13.db`.

## 2. Neon PostgreSQL + pgvector (Stage 1)
1. Create a Neon project (EU region) at https://neon.tech and copy the pooled/direct connection string.
2. Put `DATABASE_URL=postgresql://...` in `.env` (keep `DEV_MODE=false`, `APP_MODE=sync`).
3. Run Alembic migrations:
   ```bash
   .venv/bin/alembic upgrade head
   ```
4. Migrate all 213 items from SQLite and create initial `added` events:
   ```bash
   .venv/bin/python scripts/migrate_sqlite_to_postgres.py --sqlite data/library.db
   ```

## 3. Cloudflare Worker Webhook Trap (Stage 2)
```bash
cd worker
npm install
npx wrangler login
npx wrangler d1 create save-bot-updates
# Paste the returned database_id into worker/wrangler.toml
npm run db:migrate:remote
npx wrangler secret put ALLOWED_TELEGRAM_ID
npx wrangler secret put WEBHOOK_SECRET
npx wrangler secret put SYNC_AUTH_TOKEN
# Optional instant reply when Mac is offline:
# npx wrangler secret put BOT_TOKEN
npm run deploy
```
Then add `WORKER_URL`, `WORKER_AUTH_TOKEN`, `WORKER_WEBHOOK_SECRET`, `ALLOWED_TELEGRAM_ID` to `.env` and register the Telegram webhook:
```bash
.venv/bin/python scripts/set_webhook.py
```

## 4. Mac Sync & launchd (Stage 3)
Test one sync run manually:
```bash
APP_MODE=sync .venv/bin/python -m app.main
```
Install the `launchd` agent (runs at login + every 15 min, logs in `data/logs/`):
```bash
chmod +x scripts/install_launchd.sh
./scripts/install_launchd.sh
```

## 5. DeepSeek Enrichment & Workers AI Embeddings (Stages 4 & 4b)
Add `DEEPSEEK_API_KEY` (and optionally `CF_ACCOUNT_ID`, `CF_AI_TOKEN`) to `.env`, then backfill existing items:
```bash
.venv/bin/python scripts/backfill_enrichment.py
```

## 6. Vercel Next.js Mini App & MCP Endpoint (Stages 5 & 6)
1. Deploy `web/` to Vercel (Root Directory: `web`).
2. Configure environment variables from `web/.env.example` (`DATABASE_URL`, `BOT_TOKEN`, `NEXT_PUBLIC_BOT_USERNAME`, `ALLOWED_TELEGRAM_ID`, `SESSION_SECRET`, `S3_*`, `CF_ACCOUNT_ID`, `CF_AI_TOKEN`, `MCP_BEARER_TOKEN`).
3. Set `WEBAPP_URL=https://<your-vercel-domain>` in `.env` and re-run `.venv/bin/python scripts/set_webhook.py` to activate the Telegram Mini App menu button.
4. Connect Claude custom MCP connector to `https://<your-vercel-domain>/api/mcp` with header `Authorization: Bearer <MCP_BEARER_TOKEN>`.
