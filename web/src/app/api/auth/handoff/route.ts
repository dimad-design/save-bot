import { NextRequest, NextResponse } from "next/server";
import {
  SESSION_COOKIE_NAME,
  sessionCookie,
  signHandoffToken,
  signSessionToken,
  verifyHandoffToken,
  verifySessionToken,
} from "@/lib/auth";

function config() {
  return {
    secret: process.env.SESSION_SECRET ?? "",
    allowedId: Number(process.env.ALLOWED_TELEGRAM_ID ?? "0"),
  };
}

/** Signed-in device asks for a 5-minute link that signs another browser in. */
export async function POST(request: NextRequest) {
  const { secret, allowedId } = config();
  const session = await verifySessionToken(
    request.cookies.get(SESSION_COOKIE_NAME)?.value,
    secret,
    allowedId
  );
  if (!session) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  const t = await signHandoffToken(session.telegramId, secret);
  const url = new URL("/api/auth/handoff", request.nextUrl.origin);
  url.searchParams.set("t", t);
  return NextResponse.json({ url: url.toString(), expires_in: 300 });
}

/** The other browser opens the link: set its own session, go home. */
export async function GET(request: NextRequest) {
  const { secret, allowedId } = config();
  const id = await verifyHandoffToken(request.nextUrl.searchParams.get("t"), secret, allowedId);
  if (!id) {
    return NextResponse.redirect(new URL("/login?handoff=expired", request.nextUrl.origin));
  }
  const res = NextResponse.redirect(new URL("/", request.nextUrl.origin));
  res.cookies.set(sessionCookie(await signSessionToken(id, secret)));
  res.headers.set("Cache-Control", "no-store");
  res.headers.set("Referrer-Policy", "no-referrer");
  return res;
}
