"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { SearchX } from "lucide-react";
import { SHELVES } from "@/lib/shelves";
import { Badge, Chip, ChipRow, EmptyState, Page, SearchField, SectionLabel, TopBar } from "@/components/ui";
import { GridSkeleton, ItemCard, MasonryGrid } from "@/components/ItemCard";
import { fetchJson, useLiveItems, type Item } from "@/components/library";

function SearchScreen() {
  const router = useRouter();
  const sp = useSearchParams();
  const [query, setQuery] = useState(sp.get("q") ?? "");
  const [debounced, setDebounced] = useState(query.trim());
  const [type, setType] = useState(sp.get("type") ?? "all");
  const [tag, setTag] = useState(sp.get("tag") ?? "");
  const [items, setItems] = useState<Item[] | null>(null);
  const [mode, setMode] = useState<"feed" | "fts" | "hybrid">("feed");
  const [tags, setTags] = useState<{ name: string; count: number }[]>([]);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(query.trim()), 260);
    return () => clearTimeout(t);
  }, [query]);

  useEffect(() => {
    const p = new URLSearchParams();
    if (debounced) p.set("q", debounced);
    if (type !== "all") p.set("type", type);
    if (tag) p.set("tag", tag);
    router.replace(`/search${p.size ? `?${p}` : ""}`, { scroll: false });
  }, [debounced, type, tag, router]);

  useEffect(() => {
    fetchJson<{ tags: { name: string; count: number }[] }>(`/api/tags${type !== "all" ? `?type=${type}` : ""}`)
      .then((d) => setTags(d.tags.slice(0, 30)))
      .catch(() => {});
  }, [type]);

  const active = Boolean(debounced || tag || type !== "all");

  const load = useCallback(async () => {
    if (!active) {
      setItems(null);
      return;
    }
    const p = new URLSearchParams({ limit: "60" });
    if (debounced) p.set("q", debounced);
    if (type !== "all") p.set("type", type);
    if (tag) p.set("tag", tag);
    setItems(null);
    const d = await fetchJson<{ items: Item[]; mode: "feed" | "fts" | "hybrid" }>(`/api/items?${p}`);
    setItems(d.items);
    setMode(d.mode);
  }, [active, debounced, type, tag]);

  useEffect(() => {
    load().catch(() => setItems([]));
  }, [load]);

  useLiveItems(
    useCallback((fn) => setItems((prev) => (prev ? fn(prev) : prev)), []),
    { keep: (it) => !it.archived_at && (type === "all" || it.item_type === type), reload: () => load().catch(() => {}) }
  );

  return (
    <>
      <TopBar>
        <SearchField value={query} onChange={setQuery} autoFocus={!sp.get("tag") && !sp.get("type")} />
      </TopBar>
      <Page>
        <div className="pt-2 pb-4">
          <ChipRow>
            <Chip pressed={type === "all"} onClick={() => setType("all")}>
              Все
            </Chip>
            {SHELVES.map((s) => (
              <Chip key={s.id} pressed={type === s.id} onClick={() => setType(type === s.id ? "all" : s.id)}>
                {s.label}
              </Chip>
            ))}
          </ChipRow>
        </div>

        {tag && (
          <div className="pb-4 flex items-center gap-2">
            <Chip pressed onClick={() => setTag("")}>
              #{tag} ✕
            </Chip>
          </div>
        )}

        {!active ? (
          <>
            <SectionLabel>Темы</SectionLabel>
            <ChipRow wrap>
              {tags.map((t) => (
                <Chip key={t.name} count={t.count} onClick={() => setTag(t.name)}>
                  {t.name}
                </Chip>
              ))}
            </ChipRow>
          </>
        ) : !items ? (
          <GridSkeleton />
        ) : items.length === 0 ? (
          <EmptyState
            icon={SearchX}
            title="Ничего не нашлось"
            text="Попробуйте описать словами, что на картинке или о чём ссылка."
          />
        ) : (
          <>
            <div className="flex items-center gap-2 pb-3 text-caption text-ink-muted">
              <span>
                {items.length === 60 ? "60+" : items.length} {debounced ? "по запросу" : ""}
              </span>
              {mode === "hybrid" && <Badge tone="signal">Умный поиск</Badge>}
            </div>
            <MasonryGrid>
              {items.map((it) => (
                <ItemCard key={it.id} item={it} showMeta />
              ))}
            </MasonryGrid>
          </>
        )}
      </Page>
    </>
  );
}

export default function SearchPage() {
  return (
    <Suspense>
      <SearchScreen />
    </Suspense>
  );
}
