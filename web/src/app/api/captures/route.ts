import { NextRequest, NextResponse } from "next/server";
import { getSql, ItemRow } from "@/lib/db";
import { EnrichedItemDTO, hydrateItems } from "@/lib/search";

interface CaptureRow {
  id: string;
  kind: string;
  text: string | null;
  source_url: string | null;
  source_name: string | null;
  platform: string | null;
  created_at: string;
}

export interface FeedEntry {
  id: string;
  kind: string;
  text: string | null;
  source_url: string | null;
  source_name: string | null;
  created_at: string;
  items: EnrichedItemDTO[];
}

const ITEM_COLUMNS = `
  i.id, i.user_id, i.title, i.summary, i.description, i.item_type,
  i.storage_key, i.thumb_key, i.source_url, i.source_platform,
  i.file_size, i.mime_type, i.meta_info, i.tags_text, i.status,
  i.capture_id, i.needs_review, i.archived_at, i.deleted_at, i.created_at
`;

/** "Новое": captures with their items, plus older items saved before captures existed. */
export async function GET(request: NextRequest) {
  const limit = Math.min(Math.max(Number(request.nextUrl.searchParams.get("limit") ?? "30"), 1), 60);
  try {
    const sql = getSql();
    const [captures, legacy] = await Promise.all([
      sql(
        `SELECT c.id, c.kind, c.text, c.source_url, c.source_name, c.platform, c.created_at
         FROM captures c
         WHERE EXISTS (SELECT 1 FROM items i WHERE i.capture_id = c.id AND i.deleted_at IS NULL)
         ORDER BY c.created_at DESC LIMIT $1`,
        [limit]
      ) as unknown as Promise<CaptureRow[]>,
      sql(
        `SELECT ${ITEM_COLUMNS} FROM items i
         WHERE i.capture_id IS NULL AND i.deleted_at IS NULL AND i.archived_at IS NULL
         ORDER BY i.created_at DESC LIMIT $1`,
        [limit]
      ) as unknown as Promise<ItemRow[]>,
    ]);

    const capItems = captures.length
      ? ((await sql(
          `SELECT ${ITEM_COLUMNS} FROM items i
           WHERE i.capture_id = ANY($1::text[]) AND i.deleted_at IS NULL
           ORDER BY i.created_at ASC`,
          [captures.map((c) => c.id)]
        )) as ItemRow[])
      : [];

    const hydrated = await hydrateItems([...capItems, ...legacy]);
    const byCapture = new Map<string, EnrichedItemDTO[]>();
    for (const it of hydrated) {
      if (it.capture_id) {
        const list = byCapture.get(it.capture_id) ?? [];
        list.push(it);
        byCapture.set(it.capture_id, list);
      }
    }

    const entries: FeedEntry[] = [
      ...captures.map((c) => ({
        id: c.id,
        kind: c.kind,
        text: c.text,
        source_url: c.source_url,
        source_name: c.source_name,
        created_at: c.created_at,
        items: byCapture.get(c.id) ?? [],
      })),
      ...hydrated
        .filter((it) => !it.capture_id)
        .map((it) => ({
          id: it.id,
          kind: "single",
          text: null,
          source_url: it.source_url,
          source_name: it.author,
          created_at: it.created_at,
          items: [it],
        })),
    ]
      .sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime())
      .slice(0, limit);

    return NextResponse.json({ entries });
  } catch (err) {
    console.error("GET /api/captures error:", err);
    return NextResponse.json({ error: "Failed to load feed" }, { status: 500 });
  }
}
