import { NextRequest, NextResponse } from "next/server";
import { getSql, ItemRow, recordEvent } from "@/lib/db";
import { hydrateItems } from "@/lib/search";

export async function POST(
  _request: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  const { id } = await context.params;
  const sql = getSql();

  const rows = (await sql(
    `UPDATE items SET deleted_at = NULL
     WHERE id = $1 AND deleted_at IS NOT NULL
     RETURNING id, user_id, title, summary, description, item_type,
               storage_key, thumb_key, source_url, source_platform,
               file_size, mime_type, meta_info, tags_text, status,
               capture_id, needs_review, archived_at, deleted_at, created_at`,
    [id]
  )) as ItemRow[];

  if (!rows[0]) {
    return NextResponse.json({ error: "Not found or not deleted" }, { status: 404 });
  }

  await recordEvent(id, "restored", "web", { title: rows[0].title });
  const [item] = await hydrateItems(rows);
  return NextResponse.json({ ok: true, item });
}
