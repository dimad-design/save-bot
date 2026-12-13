"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Archive,
  ArchiveRestore,
  ExternalLink,
  Film,
  LayoutGrid,
  List,
  RotateCcw,
  Search,
  Tag,
  Trash2,
  X,
} from "lucide-react";

interface LibraryItem {
  id: string;
  title: string | null;
  summary: string | null;
  description: string | null;
  item_type: string;
  source_url: string | null;
  source_platform: string;
  file_size: number;
  mime_type: string;
  tags: string[];
  archived_at: string | null;
  created_at: string;
  media_url: string | null;
  thumb_url: string | null;
}

interface TagCount {
  name: string;
  count: number;
}

const ITEM_TYPES = [
  { id: "all", label: "Все" },
  { id: "repo", label: "Репо" },
  { id: "skill", label: "Скиллы" },
  { id: "prompt", label: "Промпты" },
  { id: "component", label: "Компоненты" },
  { id: "resource", label: "Ресурсы" },
  { id: "media", label: "Медиа" },
  { id: "read", label: "Читать" },
] as const;

export function LibraryApp() {
  const [items, setItems] = useState<LibraryItem[]>([]);
  const [tags, setTags] = useState<TagCount[]>([]);
  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [activeType, setActiveType] = useState<string>("all");
  const [activeTag, setActiveTag] = useState<string>("");
  const [showArchived, setShowArchived] = useState(false);
  const [viewMode, setViewMode] = useState<"grid" | "list">("grid");
  const [searchMode, setSearchMode] = useState<"feed" | "fts" | "hybrid">("feed");
  const [loading, setLoading] = useState(true);

  const [selected, setSelected] = useState<LibraryItem | null>(null);
  const [editTagsInput, setEditTagsInput] = useState("");
  const [editType, setEditType] = useState("");
  const [saving, setSaving] = useState(false);

  const [undoToast, setUndoToast] = useState<{ id: string; title: string } | null>(null);

  useEffect(() => {
    const tg = (window as unknown as { Telegram?: { WebApp?: { ready?: () => void; expand?: () => void } } })
      .Telegram?.WebApp;
    tg?.ready?.();
    tg?.expand?.();
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedQuery(query.trim()), 260);
    return () => clearTimeout(timer);
  }, [query]);

  const loadTags = useCallback(async () => {
    try {
      const res = await fetch("/api/tags");
      if (res.ok) {
        const data = await res.json();
        setTags(data.tags || []);
      }
    } catch {
      // ignore
    }
  }, []);

  const loadItems = useCallback(async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (debouncedQuery) params.set("q", debouncedQuery);
      if (activeType !== "all") params.set("type", activeType);
      if (activeTag) params.set("tag", activeTag);
      params.set("archived", showArchived ? "archived" : "active");
      params.set("limit", "60");

      const res = await fetch(`/api/items?${params.toString()}`);
      if (res.ok) {
        const data = await res.json();
        setItems(data.items || []);
        setSearchMode(data.mode || "feed");
      }
    } finally {
      setLoading(false);
    }
  }, [debouncedQuery, activeType, activeTag, showArchived]);

  useEffect(() => {
    loadItems();
  }, [loadItems]);

  useEffect(() => {
    loadTags();
  }, [loadTags]);

  const openItem = (item: LibraryItem) => {
    setSelected(item);
    setEditTagsInput(item.tags.join(", "));
    setEditType(item.item_type);
  };

  const handleSaveMeta = async () => {
    if (!selected) return;
    setSaving(true);
    try {
      const parsedTags = editTagsInput
        .split(",")
        .map((t) => t.trim())
        .filter(Boolean);
      const res = await fetch(`/api/items/${selected.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          item_type: editType,
          tags: parsedTags,
        }),
      });
      if (res.ok) {
        const data = await res.json();
        setSelected(data.item);
        setItems((prev) => prev.map((it) => (it.id === data.item.id ? data.item : it)));
        loadTags();
      }
    } finally {
      setSaving(false);
    }
  };

  const handleToggleArchive = async (item: LibraryItem) => {
    const nextArchived = !item.archived_at;
    const res = await fetch(`/api/items/${item.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ archived: nextArchived }),
    });
    if (res.ok) {
      setItems((prev) => prev.filter((it) => it.id !== item.id));
      if (selected?.id === item.id) setSelected(null);
    }
  };

  const handleSoftDelete = async (item: LibraryItem) => {
    const res = await fetch(`/api/items/${item.id}`, { method: "DELETE" });
    if (res.ok) {
      setItems((prev) => prev.filter((it) => it.id !== item.id));
      if (selected?.id === item.id) setSelected(null);
      setUndoToast({ id: item.id, title: item.title || "Запись" });
    }
  };

  const handleUndoDelete = async () => {
    if (!undoToast) return;
    const { id } = undoToast;
    setUndoToast(null);
    const res = await fetch(`/api/items/${id}/restore`, { method: "POST" });
    if (res.ok) {
      loadItems();
    }
  };

  const isVideo = (item: LibraryItem) =>
    item.mime_type?.startsWith("video/") || item.item_type === "video";

  return (
    <div className="min-h-dvh pb-24">
      {/* Sticky Top Bar */}
      <header className="sticky top-0 z-20 bg-surface/90 backdrop-blur-md border-b border-surface-border px-3 pt-3 pb-2.5 space-y-2.5">
        <div className="flex items-center gap-2 max-w-5xl mx-auto">
          <div className="relative flex-1">
            <Search className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Поиск по библиотеке..."
              className="w-full h-10 pl-9 pr-8 rounded-xl bg-surface-card border border-surface-border text-sm text-zinc-100 placeholder:text-zinc-500 focus:outline-none focus:border-zinc-500"
            />
            {query && (
              <button
                type="button"
                onClick={() => setQuery("")}
                aria-label="Очистить поиск"
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-zinc-400 hover:text-zinc-200"
              >
                <X className="w-4 h-4" />
              </button>
            )}
          </div>

          <button
            type="button"
            onClick={() => setShowArchived((v) => !v)}
            aria-label="Архив"
            className={`h-10 px-3 rounded-xl border text-xs font-medium flex items-center gap-1.5 transition ${
              showArchived
                ? "bg-amber-500/15 border-amber-500/40 text-amber-300"
                : "bg-surface-card border-surface-border text-zinc-300"
            }`}
          >
            <Archive className="w-4 h-4" />
            <span className="hidden sm:inline">Архив</span>
          </button>

          <button
            type="button"
            onClick={() => setViewMode((v) => (v === "grid" ? "list" : "grid"))}
            aria-label="Переключить вид"
            className="h-10 w-10 rounded-xl bg-surface-card border border-surface-border flex items-center justify-center text-zinc-300"
          >
            {viewMode === "grid" ? <List className="w-4 h-4" /> : <LayoutGrid className="w-4 h-4" />}
          </button>
        </div>

        {/* Type filter chips */}
        <div className="max-w-5xl mx-auto flex items-center gap-1.5 overflow-x-auto no-scrollbar">
          {ITEM_TYPES.map((t) => {
            const active = activeType === t.id;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => setActiveType(t.id)}
                className={`shrink-0 px-3 py-1.5 rounded-full text-xs font-medium transition ${
                  active
                    ? "bg-zinc-100 text-zinc-950"
                    : "bg-surface-card text-zinc-300 border border-surface-border hover:border-zinc-600"
                }`}
              >
                {t.label}
              </button>
            );
          })}
          {debouncedQuery && (
            <span className="ml-auto shrink-0 text-[11px] text-zinc-500 px-2">
              {searchMode === "hybrid" ? "Hybrid AI" : "FTS"}
            </span>
          )}
        </div>

        {/* Tag filter chips */}
        {tags.length > 0 && (
          <div className="max-w-5xl mx-auto flex items-center gap-1.5 overflow-x-auto no-scrollbar">
            <Tag className="w-3.5 h-3.5 text-zinc-500 shrink-0 mr-0.5" />
            {tags.slice(0, 20).map((t) => {
              const active = activeTag === t.name;
              return (
                <button
                  key={t.name}
                  type="button"
                  onClick={() => setActiveTag(active ? "" : t.name)}
                  className={`shrink-0 px-2.5 py-1 rounded-full text-[11px] transition ${
                    active
                      ? "bg-indigo-500/25 text-indigo-200 border border-indigo-400/50"
                      : "bg-surface-elevated text-zinc-400 hover:text-zinc-200"
                  }`}
                >
                  #{t.name}
                </button>
              );
            })}
          </div>
        )}
      </header>

      {/* Main Content */}
      <main className="max-w-5xl mx-auto px-3 pt-3">
        {loading ? (
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-2.5">
            {Array.from({ length: 8 }).map((_, idx) => (
              <div
                key={idx}
                className="aspect-[4/5] rounded-2xl bg-surface-card border border-surface-border animate-pulse"
              />
            ))}
          </div>
        ) : items.length === 0 ? (
          <div className="py-20 text-center space-y-2 text-zinc-400">
            <p className="text-sm">Ничего не найдено</p>
            {(debouncedQuery || activeType !== "all" || activeTag) && (
              <button
                type="button"
                onClick={() => {
                  setQuery("");
                  setActiveType("all");
                  setActiveTag("");
                }}
                className="text-xs text-indigo-400 hover:underline"
              >
                Сбросить фильтры
              </button>
            )}
          </div>
        ) : viewMode === "grid" ? (
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-2.5">
            {items.map((item) => {
              const previewUrl = item.thumb_url || (!isVideo(item) ? item.media_url : null);
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => openItem(item)}
                  className="group text-left rounded-2xl overflow-hidden bg-surface-card border border-surface-border hover:border-zinc-600 transition flex flex-col"
                >
                  <div className="relative aspect-[4/4] w-full bg-surface-elevated overflow-hidden">
                    {previewUrl ? (
                      <img
                        src={previewUrl}
                        alt={item.title || "Media preview"}
                        loading="lazy"
                        className="w-full h-full object-cover group-hover:scale-[1.02] transition duration-300"
                      />
                    ) : (
                      <div className="w-full h-full flex items-center justify-center text-zinc-600 text-xs uppercase tracking-wider">
                        {item.source_platform}
                      </div>
                    )}
                    <span className="absolute top-2 left-2 px-2 py-0.5 rounded-full text-[10px] font-medium bg-black/70 text-zinc-200 backdrop-blur-sm">
                      {item.item_type}
                    </span>
                    {isVideo(item) && (
                      <span className="absolute top-2 right-2 p-1 rounded-full bg-black/70 text-zinc-200">
                        <Film className="w-3 h-3" />
                      </span>
                    )}
                  </div>
                  <div className="p-2.5 space-y-1 flex-1 flex flex-col">
                    <p className="text-xs font-medium text-zinc-100 line-clamp-2 leading-snug">
                      {item.title || item.source_url || "Без названия"}
                    </p>
                    {item.tags.length > 0 && (
                      <div className="flex flex-wrap gap-1 pt-0.5 mt-auto">
                        {item.tags.slice(0, 3).map((tag) => (
                          <span key={tag} className="text-[10px] text-zinc-400">
                            #{tag}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                </button>
              );
            })}
          </div>
        ) : (
          <div className="space-y-2">
            {items.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => openItem(item)}
                className="w-full text-left p-3 rounded-2xl bg-surface-card border border-surface-border hover:border-zinc-600 flex items-center gap-3"
              >
                {(item.thumb_url || (!isVideo(item) && item.media_url)) && (
                  <img
                    src={item.thumb_url || item.media_url || ""}
                    alt=""
                    loading="lazy"
                    className="w-14 h-14 rounded-xl object-cover shrink-0 bg-surface-elevated"
                  />
                )}
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex items-center gap-2">
                    <span className="text-[10px] uppercase tracking-wide px-1.5 py-0.5 rounded bg-surface-elevated text-zinc-300">
                      {item.item_type}
                    </span>
                    <span className="text-[11px] text-zinc-500 truncate">
                      {item.source_platform}
                    </span>
                  </div>
                  <p className="text-sm font-medium text-zinc-100 truncate">
                    {item.title || item.source_url || "Без названия"}
                  </p>
                  {item.summary && (
                    <p className="text-xs text-zinc-400 line-clamp-1">{item.summary}</p>
                  )}
                </div>
              </button>
            ))}
          </div>
        )}
      </main>

      {/* Item Detail Sheet */}
      {selected && (
        <div
          className="fixed inset-0 z-40 bg-black/75 backdrop-blur-sm flex items-end sm:items-center justify-center p-0 sm:p-4"
          onClick={() => setSelected(null)}
        >
          <div
            className="w-full sm:max-w-lg max-h-[90dvh] overflow-y-auto rounded-t-3xl sm:rounded-3xl bg-surface-card border border-surface-border p-4 space-y-4"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <h2 className="text-base font-semibold text-zinc-100 leading-snug">
                  {selected.title || "Без названия"}
                </h2>
                <p className="text-xs text-zinc-400 mt-0.5">
                  {selected.source_platform} •{" "}
                  {new Date(selected.created_at).toLocaleDateString("ru-RU")}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelected(null)}
                className="p-1.5 rounded-full bg-surface-elevated text-zinc-300"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {selected.media_url && (
              <div className="rounded-2xl overflow-hidden bg-black">
                {isVideo(selected) ? (
                  <video
                    src={selected.media_url}
                    poster={selected.thumb_url || undefined}
                    controls
                    playsInline
                    className="w-full max-h-[45dvh] object-contain"
                  />
                ) : selected.mime_type?.startsWith("image/") ? (
                  <img
                    src={selected.media_url}
                    alt={selected.title || ""}
                    className="w-full max-h-[45dvh] object-contain"
                  />
                ) : null}
              </div>
            )}

            {(selected.summary || selected.description) && (
              <p className="text-sm text-zinc-300 leading-relaxed whitespace-pre-line">
                {selected.summary || selected.description}
              </p>
            )}

            {selected.source_url && (
              <a
                href={selected.source_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 text-xs text-indigo-400 hover:underline break-all"
              >
                <ExternalLink className="w-3.5 h-3.5 shrink-0" />
                <span>{selected.source_url}</span>
              </a>
            )}

            {/* Inline Type & Tags Editor */}
            <div className="space-y-3 pt-2 border-t border-surface-border">
              <div className="flex items-center gap-2">
                <label className="text-xs text-zinc-400 w-12 shrink-0">Тип</label>
                <select
                  value={editType}
                  onChange={(e) => setEditType(e.target.value)}
                  className="flex-1 h-9 px-2.5 rounded-xl bg-surface-elevated border border-surface-border text-xs text-zinc-100"
                >
                  {ITEM_TYPES.filter((t) => t.id !== "all").map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.label}
                    </option>
                  ))}
                </select>
              </div>
              <div className="flex items-center gap-2">
                <label className="text-xs text-zinc-400 w-12 shrink-0">Теги</label>
                <input
                  type="text"
                  value={editTagsInput}
                  onChange={(e) => setEditTagsInput(e.target.value)}
                  placeholder="design, motion, typography"
                  className="flex-1 h-9 px-2.5 rounded-xl bg-surface-elevated border border-surface-border text-xs text-zinc-100"
                />
              </div>
              <button
                type="button"
                disabled={saving}
                onClick={handleSaveMeta}
                className="w-full h-9 rounded-xl bg-zinc-100 text-zinc-950 text-xs font-semibold disabled:opacity-50"
              >
                {saving ? "Сохраняю..." : "Сохранить тип и теги"}
              </button>
            </div>

            {/* Archive & Soft Delete Actions */}
            <div className="flex items-center gap-2 pt-1">
              <button
                type="button"
                onClick={() => handleToggleArchive(selected)}
                className="flex-1 h-10 rounded-xl bg-surface-elevated border border-surface-border text-xs font-medium text-zinc-200 flex items-center justify-center gap-1.5"
              >
                {selected.archived_at ? (
                  <>
                    <ArchiveRestore className="w-4 h-4" />
                    <span>Из архива</span>
                  </>
                ) : (
                  <>
                    <Archive className="w-4 h-4" />
                    <span>В архив</span>
                  </>
                )}
              </button>
              <button
                type="button"
                onClick={() => handleSoftDelete(selected)}
                className="flex-1 h-10 rounded-xl bg-red-950/60 border border-red-900/60 text-xs font-medium text-red-300 flex items-center justify-center gap-1.5"
              >
                <Trash2 className="w-4 h-4" />
                <span>Удалить</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Undo Soft Delete Toast */}
      {undoToast && (
        <div className="fixed bottom-5 left-1/2 -translate-x-1/2 z-50 w-[calc(100%-1.5rem)] max-w-md rounded-2xl bg-zinc-900 border border-zinc-700 px-4 py-3 shadow-xl flex items-center justify-between gap-3">
          <span className="text-xs text-zinc-200 truncate">
            Удалено: {undoToast.title}
          </span>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={handleUndoDelete}
              className="px-2.5 py-1 rounded-lg bg-zinc-100 text-zinc-950 text-xs font-semibold flex items-center gap-1"
            >
              <RotateCcw className="w-3 h-3" />
              <span>Отменить</span>
            </button>
            <button
              type="button"
              onClick={() => setUndoToast(null)}
              className="text-zinc-400 hover:text-zinc-200"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
