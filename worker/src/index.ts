export interface Env {
  DB: D1Database;
  ALLOWED_TELEGRAM_ID: string;
  WEBHOOK_SECRET: string;
  SYNC_AUTH_TOKEN: string;
  BOT_TOKEN?: string;
  INSTANT_REPLY?: string;
}

interface TelegramUser {
  id: number;
}

interface TelegramChat {
  id: number;
}

interface TelegramMessage {
  message_id: number;
  from?: TelegramUser;
  chat: TelegramChat;
  text?: string;
}

interface TelegramUpdate {
  update_id: number;
  message?: TelegramMessage;
  edited_message?: TelegramMessage;
  callback_query?: {
    id: string;
    from: TelegramUser;
    message?: TelegramMessage;
  };
  my_chat_member?: { from: TelegramUser };
  chat_member?: { from: TelegramUser };
}

function timingSafeEqual(a: string, b: string): boolean {
  if (!a || !b || a.length !== b.length) return false;
  let mismatch = 0;
  for (let i = 0; i < a.length; i++) {
    mismatch |= a.charCodeAt(i) ^ b.charCodeAt(i);
  }
  return mismatch === 0;
}

function extractSenderId(update: TelegramUpdate): number | null {
  return (
    update.message?.from?.id ??
    update.edited_message?.from?.id ??
    update.callback_query?.from?.id ??
    update.my_chat_member?.from?.id ??
    update.chat_member?.from?.id ??
    null
  );
}

function isAuthorizedSync(request: Request, env: Env): boolean {
  const authHeader = request.headers.get("Authorization") ?? "";
  const prefix = "Bearer ";
  if (!authHeader.startsWith(prefix)) return false;
  const token = authHeader.slice(prefix.length).trim();
  return timingSafeEqual(token, env.SYNC_AUTH_TOKEN);
}

async function sendInstantAck(env: Env, chatId: number, replyToMessageId: number): Promise<void> {
  if (!env.BOT_TOKEN) return;
  try {
    await fetch(`https://api.telegram.org/bot${env.BOT_TOKEN}/sendMessage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        chat_id: chatId,
        reply_to_message_id: replyToMessageId,
        text: "📥 Принято в очередь. Обработаю, когда Mac выйдет в сеть.",
        disable_notification: true,
      }),
    });
  } catch {
    // Non-fatal: update is already safely queued in D1
  }
}

export default {
  async fetch(request: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
    const url = new URL(request.url);
    const { pathname } = url;

    if (request.method === "GET" && pathname === "/health") {
      return Response.json({ ok: true });
    }

    // 1. Telegram Webhook Trap: POST /tg/<secret>
    if (request.method === "POST" && pathname.startsWith("/tg/")) {
      const pathSecret = pathname.slice("/tg/".length);
      const headerSecret = request.headers.get("X-Telegram-Bot-Api-Secret-Token") ?? "";

      if (
        !timingSafeEqual(pathSecret, env.WEBHOOK_SECRET) ||
        !timingSafeEqual(headerSecret, env.WEBHOOK_SECRET)
      ) {
        return new Response("Forbidden", { status: 403 });
      }

      let rawText: string;
      let update: TelegramUpdate;
      try {
        rawText = await request.text();
        update = JSON.parse(rawText) as TelegramUpdate;
      } catch {
        return new Response("Bad Request", { status: 400 });
      }

      if (typeof update.update_id !== "number") {
        return new Response("Invalid update", { status: 400 });
      }

      const allowedId = Number(env.ALLOWED_TELEGRAM_ID);
      const senderId = extractSenderId(update);

      // Silently drop updates from anyone else (return 200 so Telegram doesn't retry)
      if (!allowedId || senderId !== allowedId) {
        return Response.json({ ok: true, ignored: true });
      }

      await env.DB.prepare(
        "INSERT OR IGNORE INTO updates (update_id, json, received_at) VALUES (?, ?, datetime('now'))"
      )
        .bind(update.update_id, rawText)
        .run();

      if (env.INSTANT_REPLY === "true" && update.message?.chat?.id) {
        ctx.waitUntil(sendInstantAck(env, update.message.chat.id, update.message.message_id));
      }

      return Response.json({ ok: true, queued: update.update_id });
    }

    // 2. Pull pending updates for Mac sync: GET /pending
    if (request.method === "GET" && pathname === "/pending") {
      if (!isAuthorizedSync(request, env)) {
        return new Response("Unauthorized", { status: 401 });
      }

      const limitParam = Number(url.searchParams.get("limit") ?? "50");
      const limit = Number.isFinite(limitParam) ? Math.min(Math.max(limitParam, 1), 100) : 50;

      const { results } = await env.DB.prepare(
        "SELECT update_id, json, received_at FROM updates WHERE acked_at IS NULL ORDER BY update_id ASC LIMIT ?"
      )
        .bind(limit)
        .all<{ update_id: number; json: string; received_at: string }>();

      const updates = (results ?? []).map((row) => ({
        update_id: row.update_id,
        json: JSON.parse(row.json),
        received_at: row.received_at,
      }));

      return Response.json({ updates });
    }

    // 3. Acknowledge processed updates: POST /ack
    if (request.method === "POST" && pathname === "/ack") {
      if (!isAuthorizedSync(request, env)) {
        return new Response("Unauthorized", { status: 401 });
      }

      let body: { update_ids?: unknown };
      try {
        body = (await request.json()) as { update_ids?: unknown };
      } catch {
        return new Response("Bad Request", { status: 400 });
      }

      const ids = Array.isArray(body.update_ids)
        ? body.update_ids.filter((id): id is number => typeof id === "number" && Number.isInteger(id))
        : [];

      if (ids.length === 0) {
        return Response.json({ ok: true, acked: 0 });
      }

      const stmts = ids.map((id) =>
        env.DB.prepare("UPDATE updates SET acked_at = datetime('now') WHERE update_id = ?").bind(id)
      );
      await env.DB.batch(stmts);

      return Response.json({ ok: true, acked: ids.length });
    }

    return new Response("Not Found", { status: 404 });
  },
};
