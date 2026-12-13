import { NextResponse } from "next/server";
import { getSql } from "@/lib/db";
import { getPresignedMediaUrl } from "@/lib/r2";

export async function GET() {
  try {
    const sql = getSql();
    const [counts, covers, extra] = await Promise.all([
      sql(
        `SELECT item_type, COUNT(*)::int AS count
         FROM items WHERE deleted_at IS NULL AND archived_at IS NULL
         GROUP BY item_type`
      ) as unknown as Promise<{ item_type: string; count: number }[]>,
      sql(
        `SELECT item_type, key FROM (
           SELECT item_type,
                  coalesce(thumb_key, CASE WHEN mime_type LIKE 'image/%' THEN storage_key END) AS key,
                  row_number() OVER (PARTITION BY item_type ORDER BY created_at DESC) AS rn
           FROM items
           WHERE deleted_at IS NULL AND archived_at IS NULL
             AND (thumb_key IS NOT NULL OR mime_type LIKE 'image/%')
         ) s WHERE rn <= 3`
      ) as unknown as Promise<{ item_type: string; key: string }[]>,
      sql(
        `SELECT
           COUNT(*) FILTER (WHERE needs_review AND archived_at IS NULL)::int AS review,
           COUNT(*) FILTER (WHERE archived_at IS NOT NULL)::int AS archived
         FROM items WHERE deleted_at IS NULL`
      ) as unknown as Promise<{ review: number; archived: number }[]>,
    ]);

    const coverUrls: Record<string, string[]> = {};
    await Promise.all(
      covers.map(async (c) => {
        const url = await getPresignedMediaUrl(c.key, 3600);
        if (url) (coverUrls[c.item_type] ??= []).push(url);
      })
    );

    return NextResponse.json({
      shelves: Object.fromEntries(
        counts.map((c) => [c.item_type, { count: c.count, covers: coverUrls[c.item_type] ?? [] }])
      ),
      review: extra[0]?.review ?? 0,
      archived: extra[0]?.archived ?? 0,
    });
  } catch (err) {
    console.error("GET /api/shelves error:", err);
    return NextResponse.json({ error: "Failed to load shelves" }, { status: 500 });
  }
}
