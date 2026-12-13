export const SESSION_COOKIE_NAME = "savelib_session";
const MAX_AUTH_AGE_SECONDS = 86400; // 24 hours for Telegram auth payloads
export const SESSION_TTL_SECONDS = 60 * 60 * 24 * 365; // 1 year, renewed on use
/** Re-issue the session cookie once it is older than this (sliding expiry). */
export const SESSION_RENEW_AFTER_SECONDS = 60 * 60 * 24;

/** Cookie options for the session. `none` is needed inside Telegram Web's iframe. */
export function sessionCookie(token: string, sameSite: "lax" | "none" = "lax") {
  const secure = process.env.NODE_ENV === "production";
  return {
    name: SESSION_COOKIE_NAME,
    value: token,
    httpOnly: true,
    secure,
    sameSite: secure ? sameSite : ("lax" as const),
    path: "/",
    maxAge: SESSION_TTL_SECONDS,
  };
}

const encoder = new TextEncoder();

function toHex(bytes: Uint8Array): string {
  return Array.from(bytes)
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

function timingSafeEqualHex(a: string, b: string): boolean {
  if (!a || !b || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) {
    diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  }
  return diff === 0;
}

async function hmacSha256Raw(keyBytes: Uint8Array, message: string): Promise<Uint8Array> {
  const key = await crypto.subtle.importKey(
    "raw",
    keyBytes.buffer as ArrayBuffer,
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"]
  );
  const sig = await crypto.subtle.sign("HMAC", key, encoder.encode(message));
  return new Uint8Array(sig);
}

async function sha256Raw(message: string): Promise<Uint8Array> {
  const digest = await crypto.subtle.digest("SHA-256", encoder.encode(message));
  return new Uint8Array(digest);
}

export interface VerifiedTelegramUser {
  id: number;
  username?: string;
  first_name?: string;
}

/**
 * Verify Telegram Mini App `initData` string using HMAC-SHA256 with "WebAppData" + BOT_TOKEN
 * and enforce ALLOWED_TELEGRAM_ID allowlist.
 */
export async function verifyTelegramInitData(
  initData: string,
  botToken: string,
  allowedTelegramId: number
): Promise<VerifiedTelegramUser | null> {
  if (!initData || !botToken || !allowedTelegramId) return null;

  const params = new URLSearchParams(initData);
  const receivedHash = params.get("hash");
  if (!receivedHash) return null;

  const authDate = Number(params.get("auth_date") ?? "0");
  const nowSec = Math.floor(Date.now() / 1000);
  if (!authDate || Math.abs(nowSec - authDate) > MAX_AUTH_AGE_SECONDS) {
    return null;
  }

  const pairs: string[] = [];
  params.forEach((value, key) => {
    if (key !== "hash") {
      pairs.push(`${key}=${value}`);
    }
  });
  pairs.sort();
  const dataCheckString = pairs.join("\n");

  const secretKey = await hmacSha256Raw(encoder.encode("WebAppData"), botToken);
  const computedHash = toHex(await hmacSha256Raw(secretKey, dataCheckString));

  if (!timingSafeEqualHex(computedHash, receivedHash.toLowerCase())) {
    return null;
  }

  const userJson = params.get("user");
  if (!userJson) return null;

  try {
    const user = JSON.parse(userJson) as VerifiedTelegramUser;
    if (Number(user.id) !== allowedTelegramId) {
      return null;
    }
    return user;
  } catch {
    return null;
  }
}

export interface TelegramLoginWidgetPayload {
  id: number;
  first_name?: string;
  last_name?: string;
  username?: string;
  photo_url?: string;
  auth_date: number;
  hash: string;
}

/**
 * Verify Telegram Login Widget callback payload using HMAC-SHA256 with SHA256(BOT_TOKEN)
 * and enforce ALLOWED_TELEGRAM_ID allowlist.
 */
export async function verifyTelegramLoginWidget(
  payload: TelegramLoginWidgetPayload,
  botToken: string,
  allowedTelegramId: number
): Promise<VerifiedTelegramUser | null> {
  if (!payload?.hash || !botToken || !allowedTelegramId) return null;

  const nowSec = Math.floor(Date.now() / 1000);
  if (!payload.auth_date || Math.abs(nowSec - Number(payload.auth_date)) > MAX_AUTH_AGE_SECONDS) {
    return null;
  }

  const entries = Object.entries(payload)
    .filter(([k, v]) => k !== "hash" && v !== undefined && v !== null && v !== "")
    .map(([k, v]) => `${k}=${v}`)
    .sort();

  const dataCheckString = entries.join("\n");
  const secretKey = await sha256Raw(botToken);
  const computedHash = toHex(await hmacSha256Raw(secretKey, dataCheckString));

  if (!timingSafeEqualHex(computedHash, payload.hash.toLowerCase())) {
    return null;
  }

  if (Number(payload.id) !== allowedTelegramId) {
    return null;
  }

  return {
    id: Number(payload.id),
    username: payload.username,
    first_name: payload.first_name,
  };
}

/**
 * Sign an httpOnly session cookie value (`telegramId.exp.hmacHex`) using Web Crypto.
 */
export async function signSessionToken(telegramId: number, secret: string): Promise<string> {
  const exp = Math.floor(Date.now() / 1000) + SESSION_TTL_SECONDS;
  const body = `${telegramId}.${exp}`;
  const sig = toHex(await hmacSha256Raw(encoder.encode(secret), body));
  return `${body}.${sig}`;
}

/**
 * Verify session cookie value in Edge middleware or Node route handlers.
 */
export async function verifySessionToken(
  token: string | undefined,
  secret: string,
  allowedTelegramId: number
): Promise<{ telegramId: number; exp: number } | null> {
  if (!token || !secret || !allowedTelegramId) return null;
  const parts = token.split(".");
  if (parts.length !== 3) return null;

  const [idStr, expStr, sig] = parts;
  const telegramId = Number(idStr);
  const exp = Number(expStr);
  if (!Number.isInteger(telegramId) || telegramId !== allowedTelegramId) return null;
  if (!Number.isInteger(exp) || exp < Math.floor(Date.now() / 1000)) return null;

  const expectedSig = toHex(await hmacSha256Raw(encoder.encode(secret), `${idStr}.${expStr}`));
  if (!timingSafeEqualHex(sig, expectedSig)) return null;

  return { telegramId, exp };
}

export function timingSafeEqualString(a: string, b: string): boolean {
  if (!a || !b || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) {
    diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  }
  return diff === 0;
}

/** Short-lived link that signs another browser in (Telegram Mini App -> Safari). */
const HANDOFF_TTL_SECONDS = 5 * 60;

export async function signHandoffToken(telegramId: number, secret: string): Promise<string> {
  const exp = Math.floor(Date.now() / 1000) + HANDOFF_TTL_SECONDS;
  const body = `${telegramId}.${exp}`;
  const sig = toHex(await hmacSha256Raw(encoder.encode(secret), `handoff:${body}`));
  return `${body}.${sig}`;
}

export async function verifyHandoffToken(
  token: string | null | undefined,
  secret: string,
  allowedTelegramId: number
): Promise<number | null> {
  if (!token || !secret || !allowedTelegramId) return null;
  const [idStr, expStr, sig] = token.split(".");
  if (!idStr || !expStr || !sig) return null;
  const id = Number(idStr);
  const exp = Number(expStr);
  if (id !== allowedTelegramId || !Number.isInteger(exp) || exp < Math.floor(Date.now() / 1000)) return null;
  const expected = toHex(await hmacSha256Raw(encoder.encode(secret), `handoff:${idStr}.${expStr}`));
  return timingSafeEqualHex(sig, expected) ? id : null;
}
