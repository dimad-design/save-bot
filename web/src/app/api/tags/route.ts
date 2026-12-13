import { NextResponse } from "next/server";
import { getSql } from "@/lib/db";

export async function GET() {
  try {
    const sql = getSql();
    const rows = (await sql(
      `SELECT t.name, COUNT(it.item_id)::int AS count
       FROM tags t
       JOIN item_tags it ON it.tag_id = t.id
       JOIN items i ON i.id = it.item_id
       WHERE i.deleted_at IS NULL
       GROUP BY t.name
       ORDER BY count DESC, t.name ASC
       LIMIT 60`
    )) as { name: string; count: number }[];
    return NextResponse.json({ tags: rows });
  } catch (err) {
    console.error("GET /api/tags error:", err);
    return NextResponse.json({ error: "Failed to load tags" }, { status: 500 });
  }
}
