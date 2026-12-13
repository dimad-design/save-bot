import { NextRequest, NextResponse } from "next/server";
import {
  SESSION_COOKIE_NAME,
  signSessionToken,
  verifyTelegramInitData,
} from "@/lib/auth";

export async function POST(request: NextRequest) {
  const botToken = process.env.BOT_TOKEN ?? "";
  const allowedId = Number(process.env.ALLOWED_TELEGRAM_ID ?? "0");
  const sessionSecret = process.env.SESSION_SECRET ?? "";

  if (!botToken || !allowedId || !sessionSecret) {
    return NextResponse.json({ error: "Server auth is not configured" }, { status: 500 });
  }

  let body: { initData?: string };
  try {
    body = (await request.json()) as { initData?: string };
  } catch {
    return NextResponse.json({ error: "Invalid JSON" }, { status: 400 });
  }

  const user = await verifyTelegramInitData(body.initData ?? "", botToken, allowedId);
  if (!user) {
    return NextResponse.json({ error: "Forbidden" }, { status: 403 });
  }

  const token = await signSessionToken(user.id, sessionSecret);
  const res = NextResponse.json({ ok: true, user });
  res.cookies.set({
    name: SESSION_COOKIE_NAME,
    value: token,
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "none",
    path: "/",
    maxAge: 60 * 60 * 24 * 30,
  });
  return res;
}
