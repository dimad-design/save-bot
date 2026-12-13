import { NextRequest, NextResponse } from "next/server";
import { searchLibraryItems } from "@/lib/search";

export async function GET(request: NextRequest) {
  const sp = request.nextUrl.searchParams;
  const query = sp.get("q") ?? undefined;
  const type = sp.get("type") ?? undefined;
  const tagsParam = sp.get("tags") ?? sp.get("tag") ?? "";
  const tags = tagsParam
    .split(",")
    .map((t) => t.trim())
    .filter(Boolean);
  const archivedParam = sp.get("archived");
  const archived =
    archivedParam === "archived" || archivedParam === "true"
      ? "archived"
      : archivedParam === "all"
      ? "all"
      : "active";
  const limit = Number(sp.get("limit") ?? "30");
  const offset = Number(sp.get("offset") ?? "0");

  try {
    const result = await searchLibraryItems({
      query,
      type,
      tags,
      archived,
      review: sp.get("review") === "1",
      limit: Number.isFinite(limit) ? limit : 30,
      offset: Number.isFinite(offset) ? offset : 0,
    });
    return NextResponse.json(result);
  } catch (err) {
    console.error("GET /api/items error:", err);
    return NextResponse.json({ error: "Failed to load items" }, { status: 500 });
  }
}
