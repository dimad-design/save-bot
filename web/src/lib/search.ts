import { getSql, ItemRow } from "@/lib/db";
import { getPresignedMediaUrl } from "@/lib/r2";

export interface GalleryEntryDTO {
  url: string | null;
  thumb_url: string | null;
  kind: "video" | "image";
  ratio: number | null;
}

export interface EnrichedItemDTO
  extends Omit<ItemRow, "storage_key" | "thumb_key" | "meta_info"> {
  tags: string[];
  media_url: string | null;
  thumb_url: string | null;
  kind: "video" | "image" | "page";
  ratio: number | null;
  gallery_count: number;
  gallery?: GalleryEntryDTO[];
  note: string | null;
  author: string | null;
}

type Meta = Record<string, unknown> & {
  width?: number;
  height?: number;
  gallery?: { key?: string; thumb_key?: string | null; kind?: string; mime?: string; width?: number; height?: number }[];
  user_note?: string;
  author?: string;
};

function ratioOf(w: unknown, h: unknown): number | null {
  const wn = Number(w);
  const hn = Number(h);
  return wn > 0 && hn > 0 ? Math.round((wn / hn) * 1000) / 1000 : null;
}

export async function embedQuery(text: string): Promise<number[] | null> {
  const accountId = process.env.CF_ACCOUNT_ID;
  const token = process.env.CF_AI_TOKEN;
  const model = process.env.CF_EMBEDDING_MODEL || "@cf/baai/bge-m3";
  if (!accountId || !token || !text.trim()) return null;

  try {
    const resp = await fetch(
      `https://api.cloudflare.com/client/v4/accounts/${accountId}/ai/run/${model}`,
      {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ text: [text.trim().slice(0, 1000)] }),
      }
    );
    if (!resp.ok) return null;
    const json = (await resp.json()) as { result?: { data?: number[][] } };
    const vec = json?.result?.data?.[0];
    return Array.isArray(vec) && vec.length > 0 ? vec : null;
  } catch {
    return null;
  }
}

export async function hydrateItems(
  rows: ItemRow[],
  opts: { gallery?: boolean } = {}
): Promise<EnrichedItemDTO[]> {
  return Promise.all(
    rows.map(async (row) => {
      const meta = (row.meta_info ?? {}) as Meta;
      const hasFile = Boolean(row.storage_key);
      const isVideo = (row.mime_type || "").startsWith("video/");
      const isImage = (row.mime_type || "").startsWith("image/");
      const kind: EnrichedItemDTO["kind"] = hasFile && isVideo ? "video" : hasFile && isImage ? "image" : "page";
      const [media_url, thumb_url] = await Promise.all([
        hasFile && kind !== "page" ? getPresignedMediaUrl(row.storage_key, 3600) : Promise.resolve(null),
        getPresignedMediaUrl(row.thumb_key, 3600),
      ]);
      const rawGallery = Array.isArray(meta.gallery) ? meta.gallery : [];
      let gallery: GalleryEntryDTO[] | undefined;
      if (opts.gallery && rawGallery.length > 1) {
        gallery = await Promise.all(
          rawGallery.map(async (g) => {
            const gVideo = g.kind === "video" || (g.mime || "").startsWith("video/");
            const [url, thumb] = await Promise.all([
              getPresignedMediaUrl(g.key, 3600),
              getPresignedMediaUrl(g.thumb_key, 3600),
            ]);
            return { url, thumb_url: thumb, kind: gVideo ? "video" : "image", ratio: ratioOf(g.width, g.height) } as GalleryEntryDTO;
          })
        );
      }
      const tags = row.tags_text
        ? row.tags_text
            .split(/\s+/)
            .map((t) => t.trim())
            .filter(Boolean)
        : [];
      const { storage_key: _sk, thumb_key: _tk, meta_info: _mi, ...rest } = row;
      return {
        ...rest,
        needs_review: Boolean(row.needs_review),
        tags,
        media_url,
        thumb_url,
        kind,
        ratio: ratioOf(meta.width, meta.height) ?? ratioOf(rawGallery[0]?.width, rawGallery[0]?.height),
        gallery_count: rawGallery.length,
        gallery,
        note: typeof meta.user_note === "string" ? meta.user_note : null,
        author: typeof meta.author === "string" ? meta.author : null,
      };
    })
  );
}

export interface SearchParams {
  query?: string;
  type?: string;
  tags?: string[];
  archived?: "active" | "archived" | "all";
  review?: boolean;
  limit?: number;
  offset?: number;
}

export async function searchLibraryItems(params: SearchParams): Promise<{
  items: EnrichedItemDTO[];
  mode: "feed" | "fts" | "hybrid";
}> {
  const sql = getSql();
  const limit = Math.min(Math.max(params.limit ?? 30, 1), 100);
  const offset = Math.max(params.offset ?? 0, 0);
  const query = (params.query ?? "").trim();

  const conditions: string[] = ["i.deleted_at IS NULL"];
  const values: unknown[] = [];
  let idx = 1;

  if (params.archived === "archived") {
    conditions.push("i.archived_at IS NOT NULL");
  } else if (params.archived !== "all") {
    conditions.push("i.archived_at IS NULL");
  }

  if (params.review) {
    conditions.push("i.needs_review = true");
  }

  if (params.type && params.type !== "all") {
    conditions.push(`i.item_type = $${idx++}`);
    values.push(params.type);
  }

  if (params.tags && params.tags.length > 0) {
    for (const rawTag of params.tags) {
      const clean = rawTag.trim().toLowerCase();
      if (!clean) continue;
      conditions.push(
        `EXISTS (
          SELECT 1 FROM item_tags it
          JOIN tags t ON t.id = it.tag_id
          WHERE it.item_id = i.id AND lower(t.name) = $${idx++}
        )`
      );
      values.push(clean);
    }
  }

  const baseSelect = `
    i.id, i.user_id, i.title, i.summary, i.description, i.item_type,
    i.storage_key, i.thumb_key, i.source_url, i.source_platform,
    i.file_size, i.mime_type, i.meta_info, i.tags_text, i.status,
    i.capture_id, i.needs_review, i.archived_at, i.deleted_at, i.created_at
  `;

  if (!query) {
    const q = `
      SELECT ${baseSelect}
      FROM items i
      WHERE ${conditions.join(" AND ")}
      ORDER BY i.created_at DESC
      LIMIT $${idx++} OFFSET $${idx++}
    `;
    values.push(limit, offset);
    const rows = (await sql(q, values)) as ItemRow[];
    return { items: await hydrateItems(rows), mode: "feed" };
  }

  const queryParamIdx = idx++;
  values.push(query);

  const vector = await embedQuery(query);

  if (vector) {
    const vecParamIdx = idx++;
    values.push(`[${vector.join(",")}]`);
    const q = `
      WITH scored AS (
        SELECT ${baseSelect},
          (
            coalesce(ts_rank(i.search_tsv, plainto_tsquery('russian', $${queryParamIdx}) || plainto_tsquery('simple', $${queryParamIdx})), 0) * 1.2 +
            greatest(
              coalesce(similarity(coalesce(i.title, ''), $${queryParamIdx}), 0),
              coalesce(similarity(coalesce(i.source_url, ''), $${queryParamIdx}), 0)
            ) * 0.8 +
            CASE WHEN i.embedding IS NOT NULL THEN greatest(0, 1 - (i.embedding <=> $${vecParamIdx}::vector)) * 1.5 ELSE 0 END
          ) AS score
        FROM items i
        WHERE ${conditions.join(" AND ")}
      )
      SELECT * FROM scored
      WHERE score > 0.12
      ORDER BY score DESC, created_at DESC
      LIMIT $${idx++} OFFSET $${idx++}
    `;
    values.push(limit, offset);
    const rows = (await sql(q, values)) as ItemRow[];
    return { items: await hydrateItems(rows), mode: "hybrid" };
  }

  const q = `
    WITH scored AS (
      SELECT ${baseSelect},
        (
          coalesce(ts_rank(i.search_tsv, plainto_tsquery('russian', $${queryParamIdx}) || plainto_tsquery('simple', $${queryParamIdx})), 0) * 1.5 +
          greatest(
            coalesce(similarity(coalesce(i.title, ''), $${queryParamIdx}), 0),
            coalesce(similarity(coalesce(i.source_url, ''), $${queryParamIdx}), 0)
          ) +
          CASE WHEN coalesce(i.title, '') ILIKE '%' || $${queryParamIdx} || '%'
                 OR coalesce(i.summary, '') ILIKE '%' || $${queryParamIdx} || '%'
                 OR coalesce(i.tags_text, '') ILIKE '%' || $${queryParamIdx} || '%'
                 OR coalesce(i.source_url, '') ILIKE '%' || $${queryParamIdx} || '%'
               THEN 0.35 ELSE 0 END
        ) AS score
      FROM items i
      WHERE ${conditions.join(" AND ")}
    )
    SELECT * FROM scored
    WHERE score > 0.08
    ORDER BY score DESC, created_at DESC
    LIMIT $${idx++} OFFSET $${idx++}
  `;
  values.push(limit, offset);
  const rows = (await sql(q, values)) as ItemRow[];
  return { items: await hydrateItems(rows), mode: "fts" };
}
