import { NextRequest, NextResponse } from "next/server";
import { FIXED_ITEM_TYPES, getSql, ItemRow, recordEvent } from "@/lib/db";
import { hydrateItems } from "@/lib/search";

async function syncItemTags(itemId: string, userId: string, rawTags: string[]): Promise<string[]> {
  const sql = getSql();
  const cleanTags = Array.from(
    new Set(
      rawTags
        .map((t) => t.trim().replace(/^#/, "").toLowerCase())
        .filter((t) => t.length > 0 && t.length <= 100)
    )
  );

  await sql("DELETE FROM item_tags WHERE item_id = $1", [itemId]);

  for (const name of cleanTags) {
    const existing = (await sql(
      "SELECT id FROM tags WHERE user_id = $1 AND lower(name) = $2 LIMIT 1",
      [userId, name]
    )) as { id: string }[];

    let tagId = existing[0]?.id;
    if (!tagId) {
      tagId = crypto.randomUUID();
      await sql("INSERT INTO tags (id, user_id, name) VALUES ($1, $2, $3)", [
        tagId,
        userId,
        name,
      ]);
    }
    await sql(
      "INSERT INTO item_tags (item_id, tag_id, confidence) VALUES ($1, $2, 1.0) ON CONFLICT DO NOTHING",
      [itemId, tagId]
    );
  }

  await sql("UPDATE items SET tags_text = $1 WHERE id = $2", [
    cleanTags.length > 0 ? cleanTags.join(" ") : null,
    itemId,
  ]);
  return cleanTags;
}

export async function GET(
  _request: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  const { id } = await context.params;
  const sql = getSql();
  const rows = (await sql(
    `SELECT id, user_id, title, summary, description, item_type,
            storage_key, thumb_key, source_url, source_platform,
            file_size, mime_type, meta_info, tags_text, status,
            capture_id, needs_review, archived_at, deleted_at, created_at
     FROM items WHERE id = $1 LIMIT 1`,
    [id]
  )) as ItemRow[];

  if (!rows[0]) {
    return NextResponse.json({ error: "Not found" }, { status: 404 });
  }
  const [item] = await hydrateItems(rows, { gallery: true });
  return NextResponse.json({ item });
}

export async function PATCH(
  request: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  const { id } = await context.params;
  const sql = getSql();

  const existingRows = (await sql(
    "SELECT id, user_id, title, item_type, archived_at, deleted_at FROM items WHERE id = $1 LIMIT 1",
    [id]
  )) as ItemRow[];
  const existing = existingRows[0];
  if (!existing || existing.deleted_at) {
    return NextResponse.json({ error: "Not found" }, { status: 404 });
  }

  let body: {
    title?: string;
    summary?: string;
    item_type?: string;
    tags?: string[];
    archived?: boolean;
    needs_review?: boolean;
  };
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: "Invalid JSON" }, { status: 400 });
  }

  const changes: Record<string, unknown> = {};

  if (typeof body.title === "string") {
    const cleanTitle = body.title.trim().slice(0, 500);
    await sql("UPDATE items SET title = $1 WHERE id = $2", [cleanTitle, id]);
    changes.title = cleanTitle;
  }

  if (typeof body.summary === "string") {
    const cleanSummary = body.summary.trim().slice(0, 1000);
    await sql("UPDATE items SET summary = $1 WHERE id = $2", [cleanSummary || null, id]);
    changes.summary = cleanSummary;
  }

  if (typeof body.item_type === "string") {
    const t = body.item_type.trim().toLowerCase();
    if ((FIXED_ITEM_TYPES as readonly string[]).includes(t)) {
      await sql("UPDATE items SET item_type = $1, needs_review = false WHERE id = $2", [t, id]);
      changes.item_type = t;
    }
  }

  if (body.needs_review === false) {
    await sql("UPDATE items SET needs_review = false WHERE id = $1", [id]);
    changes.needs_review = false;
  }

  if (Array.isArray(body.tags)) {
    const updatedTags = await syncItemTags(id, existing.user_id, body.tags);
    changes.tags = updatedTags;
  }

  if (typeof body.archived === "boolean") {
    if (body.archived && !existing.archived_at) {
      await sql("UPDATE items SET archived_at = NOW() WHERE id = $1", [id]);
      await recordEvent(id, "archived", "web", { title: existing.title });
    } else if (!body.archived && existing.archived_at) {
      await sql("UPDATE items SET archived_at = NULL WHERE id = $1", [id]);
      await recordEvent(id, "unarchived", "web", { title: existing.title });
    }
  }

  if (Object.keys(changes).length > 0) {
    await recordEvent(id, "updated", "web", changes);
  }

  const refreshed = (await sql(
    `SELECT id, user_id, title, summary, description, item_type,
            storage_key, thumb_key, source_url, source_platform,
            file_size, mime_type, meta_info, tags_text, status,
            capture_id, needs_review, archived_at, deleted_at, created_at
     FROM items WHERE id = $1 LIMIT 1`,
    [id]
  )) as ItemRow[];
  const [item] = await hydrateItems(refreshed, { gallery: true });
  return NextResponse.json({ item });
}

export async function DELETE(
  _request: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  const { id } = await context.params;
  const sql = getSql();

  const rows = (await sql(
    "UPDATE items SET deleted_at = NOW() WHERE id = $1 AND deleted_at IS NULL RETURNING id, title, source_url",
    [id]
  )) as { id: string; title: string | null; source_url: string | null }[];

  if (!rows[0]) {
    return NextResponse.json({ error: "Not found" }, { status: 404 });
  }

  await recordEvent(id, "deleted", "web", {
    title: rows[0].title,
    source_url: rows[0].source_url,
  });

  return NextResponse.json({ ok: true, id });
}
