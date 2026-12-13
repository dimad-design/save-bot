import { NextRequest, NextResponse } from "next/server";

/**
 * Full-page Telegram login (no popup), so it also works in an iOS home-screen app.
 * Telegram sends the user back to /login#tgAuthResult=<base64 json>.
 */
export async function GET(request: NextRequest) {
  const botId = (process.env.BOT_TOKEN ?? "").split(":")[0];
  if (!/^\d+$/.test(botId)) {
    return NextResponse.json({ error: "Server auth is not configured" }, { status: 500 });
  }
  const origin = request.nextUrl.origin;
  const url = new URL("https://oauth.telegram.org/auth");
  url.searchParams.set("bot_id", botId);
  url.searchParams.set("origin", origin);
  url.searchParams.set("request_access", "write");
  url.searchParams.set("return_to", `${origin}/login`);
  return NextResponse.redirect(url);
}
