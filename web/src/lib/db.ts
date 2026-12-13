import { neon } from "@neondatabase/serverless";

export const FIXED_ITEM_TYPES = [
  "repo",
  "skill",
  "prompt",
  "component",
  "resource",
  "media",
  "read",
] as const;

export type FixedItemType = (typeof FIXED_ITEM_TYPES)[number];

export interface ItemRow {
  id: string;
  user_id: string;
  title: string | null;
  summary: string | null;
  description: string | null;
  item_type: string;
  storage_key: string | null;
  thumb_key: string | null;
  source_url: string | null;
  source_platform: string;
  file_size: number;
  mime_type: string;
  meta_info: Record<string, unknown> | null;
  tags_text: string | null;
  status: string;
  capture_id?: string | null;
  needs_review?: boolean;
  archived_at: string | null;
  deleted_at: string | null;
  created_at: string;
  score?: number;
}

export interface EventRow {
  id: string;
  item_id: string | null;
  action: string;
  source: string;
  payload: Record<string, unknown> | null;
  created_at: string;
}

export function getSql() {
  const url = process.env.DATABASE_URL;
  if (!url) {
    throw new Error("DATABASE_URL is not configured");
  }
  return neon(url);
}

export async function recordEvent(
  itemId: string | null,
  action: string,
  source: "web" | "agent" | "bot" | "sync",
  payload?: Record<string, unknown>
): Promise<void> {
  const sql = getSql();
  const id = crypto.randomUUID();
  await sql(
    `INSERT INTO events (id, item_id, action, source, payload, created_at)
     VALUES ($1, $2, $3, $4, $5::jsonb, NOW())`,
    [id, itemId, action, source, JSON.stringify(payload ?? {})]
  );
}
