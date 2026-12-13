import { NextRequest, NextResponse } from "next/server";
import { getSql } from "@/lib/db";
import { getPresignedMediaUrl } from "@/lib/r2";

/**
 * Topic "collections" for the row above a shelf's grid: the biggest tags of
 * that shelf (or of the whole library), each with up to 3 latest covers.
 */
export async function GET(request: NextRequest) {
  const typeParam = request.nextUrl.searchParams.get("type");
  const type = typeParam && typeParam !== "all" ? typeParam : null;
  // Any word of the query may match a topic name ("loading animation" finds #animation).
  const words = (request.nextUrl.searchParams.get("q") ?? "")
    .toLowerCase()
    .split(/[\s,#]+/)
    .filter((w) => w.length >= 2)
    .map((w) => `%${w.replace(/[%_\\]/g, "\\$&")}%`);
  const q = words.length ? words : null;
  try {
    const sql = getSql();
    const rows = (await sql(
      `WITH active AS (
         SELECT i.id, i.created_at,
                coalesce(i.thumb_key, CASE WHEN i.mime_type LIKE 'image/%' THEN i.storage_key END) AS cover
         FROM items i
         WHERE i.deleted_at IS NULL AND i.archived_at IS NULL
           AND ($1::text IS NULL OR i.item_type = $1)
       ),
       top AS (
         SELECT t.id, t.name, COUNT(*)::int AS count
         FROM tags t JOIN item_tags it ON it.tag_id = t.id JOIN active a ON a.id = it.item_id
         WHERE $2::text[] IS NULL OR t.name ILIKE ANY($2::text[])
         GROUP BY t.id, t.name
         HAVING COUNT(*) >= CASE WHEN $2::text[] IS NULL THEN 2 ELSE 1 END
         ORDER BY count DESC, t.name
         LIMIT CASE WHEN $2::text[] IS NULL THEN 12 ELSE 30 END
       ),
       covers AS (
         SELECT top.id, a.cover,
                row_number() OVER (PARTITION BY top.id ORDER BY a.created_at DESC) AS rn
         FROM top JOIN item_tags it ON it.tag_id = top.id JOIN active a ON a.id = it.item_id
         WHERE a.cover IS NOT NULL
       )
       SELECT top.name, top.count,
              coalesce(array_agg(covers.cover ORDER BY covers.rn) FILTER (WHERE covers.rn <= 3), '{}') AS covers
       FROM top LEFT JOIN covers ON covers.id = top.id
       GROUP BY top.name, top.count
       ORDER BY top.count DESC, top.name`,
      [type, q]
    )) as { name: string; count: number; covers: string[] }[];

    const topics = await Promise.all(
      rows.map(async (r) => ({
        name: r.name,
        count: r.count,
        covers: (
          await Promise.all(r.covers.map((k) => getPresignedMediaUrl(k, 3600)))
        ).filter((u): u is string => Boolean(u)),
      }))
    );
    return NextResponse.json({ topics });
  } catch (err) {
    console.error("GET /api/topics error:", err);
    return NextResponse.json({ error: "Failed to load topics" }, { status: 500 });
  }
}
