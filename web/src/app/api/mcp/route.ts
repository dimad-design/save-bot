import { NextRequest, NextResponse } from "next/server";
import { timingSafeEqualString } from "@/lib/auth";
import { EventRow, getSql, ItemRow, recordEvent } from "@/lib/db";
import { hydrateItems, searchLibraryItems } from "@/lib/search";

interface JsonRpcRequest {
  jsonrpc?: string;
  id?: string | number | null;
  method?: string;
  params?: Record<string, unknown>;
}

/** The owner's name for this library, so a client knows what "mylib" points to. */
const MCP_INSTRUCTIONS =
  'This is the user\'s personal Save Library, which they call "mylib". When they say "mylib" or "mylib mcp", look here first. Use archive or delete only when they ask for it explicitly.';

const MCP_TOOLS = [
  {
    name: "search",
    description:
      'Search the user\'s personal library ("mylib") using full-text, trigram, and (when enabled) semantic vector search. Soft-deleted items are excluded.',
    inputSchema: {
      type: "object",
      properties: {
        query: { type: "string", description: "Search query text" },
        type: {
          type: "string",
          enum: ["repo", "skill", "prompt", "component", "resource", "media", "read"],
          description: "Optional shelf filter",
        },
        tags: {
          type: "array",
          items: { type: "string" },
          description: "Optional list of tags that items must match",
        },
        limit: {
          type: "integer",
          minimum: 1,
          maximum: 50,
          default: 15,
          description: "Max results to return",
        },
      },
      required: ["query"],
    },
  },
  {
    name: "get",
    description: "Fetch full details and short-lived media URLs for a single library item by ID.",
    inputSchema: {
      type: "object",
      properties: {
        id: { type: "string", description: "Item UUID" },
      },
      required: ["id"],
    },
  },
  {
    name: "recent",
    description: "List the most recently saved non-deleted items in the library.",
    inputSchema: {
      type: "object",
      properties: {
        limit: {
          type: "integer",
          minimum: 1,
          maximum: 50,
          default: 20,
        },
      },
    },
  },
  {
    name: "changes_since",
    description:
      "Read the append-only events journal (added, updated, archived, unarchived, deleted, restored, purged) since an ISO-8601 timestamp. Includes deleted items.",
    inputSchema: {
      type: "object",
      properties: {
        timestamp: {
          type: "string",
          description: "ISO-8601 UTC timestamp, e.g. 2026-12-01T00:00:00Z",
        },
        limit: {
          type: "integer",
          minimum: 1,
          maximum: 200,
          default: 100,
        },
      },
      required: ["timestamp"],
    },
  },
  {
    name: "archive",
    description: "Archive or unarchive a library item and log the event.",
    inputSchema: {
      type: "object",
      properties: {
        id: { type: "string", description: "Item UUID" },
        archived: {
          type: "boolean",
          default: true,
          description: "true to archive, false to unarchive",
        },
      },
      required: ["id"],
    },
  },
  {
    name: "delete",
    description: "Soft-delete a library item (recoverable for 30 days) and log a deleted event.",
    inputSchema: {
      type: "object",
      properties: {
        id: { type: "string", description: "Item UUID" },
      },
      required: ["id"],
    },
  },
];

function jsonRpcResult(id: string | number | null | undefined, result: unknown) {
  return NextResponse.json({ jsonrpc: "2.0", id: id ?? null, result });
}

function jsonRpcError(
  id: string | number | null | undefined,
  code: number,
  message: string,
  status = 200
) {
  return NextResponse.json(
    { jsonrpc: "2.0", id: id ?? null, error: { code, message } },
    { status }
  );
}

async function handleToolCall(name: string, args: Record<string, unknown>) {
  const sql = getSql();

  if (name === "search") {
    const query = String(args.query ?? "").trim();
    const type = typeof args.type === "string" ? args.type : undefined;
    const tags = Array.isArray(args.tags) ? args.tags.map(String) : undefined;
    const limit = typeof args.limit === "number" ? args.limit : 15;
    const result = await searchLibraryItems({
      query,
      type,
      tags,
      archived: "all",
      limit,
    });
    return {
      content: [
        {
          type: "text",
          text: JSON.stringify(result, null, 2),
        },
      ],
    };
  }

  if (name === "get") {
    const id = String(args.id ?? "");
    const rows = (await sql(
      `SELECT id, user_id, title, summary, description, item_type,
              storage_key, thumb_key, source_url, source_platform,
              file_size, mime_type, meta_info, tags_text, status,
              archived_at, deleted_at, created_at
       FROM items WHERE id = $1 LIMIT 1`,
      [id]
    )) as ItemRow[];
    if (!rows[0]) {
      return {
        isError: true,
        content: [{ type: "text", text: `Item not found: ${id}` }],
      };
    }
    const [item] = await hydrateItems(rows);
    return {
      content: [{ type: "text", text: JSON.stringify(item, null, 2) }],
    };
  }

  if (name === "recent") {
    const limit = typeof args.limit === "number" ? Math.min(Math.max(args.limit, 1), 50) : 20;
    const result = await searchLibraryItems({ archived: "active", limit });
    return {
      content: [{ type: "text", text: JSON.stringify(result.items, null, 2) }],
    };
  }

  if (name === "changes_since") {
    const ts = String(args.timestamp ?? "");
    const limit = typeof args.limit === "number" ? Math.min(Math.max(args.limit, 1), 200) : 100;
    if (!ts || Number.isNaN(Date.parse(ts))) {
      return {
        isError: true,
        content: [{ type: "text", text: "Invalid ISO-8601 timestamp" }],
      };
    }
    const events = (await sql(
      `SELECT id, item_id, action, source, payload, created_at
       FROM events
       WHERE created_at >= $1::timestamptz
       ORDER BY created_at ASC
       LIMIT $2`,
      [ts, limit]
    )) as EventRow[];
    return {
      content: [{ type: "text", text: JSON.stringify({ events, count: events.length }, null, 2) }],
    };
  }

  if (name === "archive") {
    const id = String(args.id ?? "");
    const archived = args.archived !== false;
    const rows = (await sql(
      archived
        ? "UPDATE items SET archived_at = NOW() WHERE id = $1 AND deleted_at IS NULL RETURNING id, title"
        : "UPDATE items SET archived_at = NULL WHERE id = $1 AND deleted_at IS NULL RETURNING id, title",
      [id]
    )) as { id: string; title: string | null }[];

    if (!rows[0]) {
      return {
        isError: true,
        content: [{ type: "text", text: `Active item not found: ${id}` }],
      };
    }
    await recordEvent(id, archived ? "archived" : "unarchived", "agent", {
      title: rows[0].title,
    });
    return {
      content: [
        {
          type: "text",
          text: JSON.stringify({ ok: true, id, archived }),
        },
      ],
    };
  }

  if (name === "delete") {
    const id = String(args.id ?? "");
    const rows = (await sql(
      "UPDATE items SET deleted_at = NOW() WHERE id = $1 AND deleted_at IS NULL RETURNING id, title, source_url",
      [id]
    )) as { id: string; title: string | null; source_url: string | null }[];
    if (!rows[0]) {
      return {
        isError: true,
        content: [{ type: "text", text: `Active item not found: ${id}` }],
      };
    }
    await recordEvent(id, "deleted", "agent", {
      title: rows[0].title,
      source_url: rows[0].source_url,
    });
    return {
      content: [{ type: "text", text: JSON.stringify({ ok: true, id, deleted: true }) }],
    };
  }

  throw new Error(`Unknown tool: ${name}`);
}

export async function POST(request: NextRequest) {
  const expected = process.env.MCP_BEARER_TOKEN ?? "";
  const authHeader = request.headers.get("authorization") ?? "";
  const token = authHeader.startsWith("Bearer ") ? authHeader.slice(7).trim() : "";

  if (!expected || !timingSafeEqualString(token, expected)) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  let rpc: JsonRpcRequest;
  try {
    rpc = (await request.json()) as JsonRpcRequest;
  } catch {
    return jsonRpcError(null, -32700, "Parse error", 400);
  }

  const { id, method, params } = rpc;

  if (method === "initialize") {
    return jsonRpcResult(id, {
      protocolVersion: "2024-11-05",
      capabilities: { tools: {} },
      serverInfo: { name: "save-bot-library", version: "1.0.0" },
      instructions: MCP_INSTRUCTIONS,
    });
  }

  if (method === "notifications/initialized") {
    return new NextResponse(null, { status: 202 });
  }

  if (method === "ping") {
    return jsonRpcResult(id, {});
  }

  if (method === "tools/list") {
    return jsonRpcResult(id, { tools: MCP_TOOLS });
  }

  if (method === "tools/call") {
    const toolName = String(params?.name ?? "");
    const toolArgs = (params?.arguments ?? {}) as Record<string, unknown>;
    try {
      const result = await handleToolCall(toolName, toolArgs);
      return jsonRpcResult(id, result);
    } catch (err) {
      const message = err instanceof Error ? err.message : "Tool execution failed";
      return jsonRpcError(id, -32602, message);
    }
  }

  return jsonRpcError(id, -32601, `Method not found: ${method}`);
}

export async function GET(request: NextRequest) {
  const expected = process.env.MCP_BEARER_TOKEN ?? "";
  const authHeader = request.headers.get("authorization") ?? "";
  const token = authHeader.startsWith("Bearer ") ? authHeader.slice(7).trim() : "";
  if (!expected || !timingSafeEqualString(token, expected)) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }
  return NextResponse.json({
    name: "save-bot-library",
    protocol: "mcp-jsonrpc-http",
    tools: MCP_TOOLS.map((t) => t.name),
  });
}
