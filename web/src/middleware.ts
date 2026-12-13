import { NextRequest, NextResponse } from "next/server";
import {
  SESSION_COOKIE_NAME,
  SESSION_RENEW_AFTER_SECONDS,
  SESSION_TTL_SECONDS,
  sessionCookie,
  signSessionToken,
  timingSafeEqualString,
  verifySessionToken,
} from "@/lib/auth";

export async function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;

  // Static / public assets and auth endpoints
  if (
    pathname.startsWith("/_next") ||
    pathname === "/favicon.ico" ||
    pathname === "/manifest.json" ||
    pathname === "/favicon.png" ||
    pathname === "/apple-touch-icon.png" ||
    pathname.startsWith("/icons/") ||
    pathname === "/login" ||
    pathname.startsWith("/api/auth/")
  ) {
    return NextResponse.next();
  }

  // Stage 6: MCP endpoint protected by Bearer token
  if (pathname === "/api/mcp") {
    const expected = process.env.MCP_BEARER_TOKEN ?? "";
    const authHeader = request.headers.get("authorization") ?? "";
    const token = authHeader.startsWith("Bearer ") ? authHeader.slice(7).trim() : "";
    if (!expected || !timingSafeEqualString(token, expected)) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }
    return NextResponse.next();
  }

  // All other routes (pages + /api/*) require valid signed httpOnly session cookie
  const secret = process.env.SESSION_SECRET ?? "";
  const allowedId = Number(process.env.ALLOWED_TELEGRAM_ID ?? "0");
  const token = request.cookies.get(SESSION_COOKIE_NAME)?.value;

  const session = await verifySessionToken(token, secret, allowedId);
  if (!session) {
    if (pathname.startsWith("/api/")) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }
    const loginUrl = new URL("/login", request.url);
    return NextResponse.redirect(loginUrl);
  }

  // Sliding expiry: a device that keeps opening the app stays signed in.
  const res = NextResponse.next();
  const issuedAt = session.exp - SESSION_TTL_SECONDS;
  if (Math.floor(Date.now() / 1000) - issuedAt > SESSION_RENEW_AFTER_SECONDS) {
    res.cookies.set(sessionCookie(await signSessionToken(session.telegramId, secret)));
  }
  return res;
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
