"use client";

import { use, useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Archive, ArrowLeft, CheckCheck, Search } from "lucide-react";
import { SHELF_BY_ID, countLabel } from "@/lib/shelves";
import { Button, Chip, ChipRow, EmptyState, IconButton, Page, PageHeader, TopBar } from "@/components/ui";
import { GridSkeleton, ItemCard, MasonryGrid } from "@/components/ItemCard";
import { fetchJson, useLiveItems, type Item } from "@/components/library";

const PAGE = 60;

const VIRTUAL: Record<string, { label: string; query: string; empty: string }> = {
  review: { label: "Needs a shelf", query: "review=1", empty: "Nothing to sort. The bot was sure about every item." },
  archive: { label: "Archive", query: "archived=archived", empty: "Things you archive show up here." },
};

export default function ShelfPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const router = useRouter();
  const shelf = SHELF_BY_ID[id];
  const virtual = VIRTUAL[id];
  const title = shelf?.label ?? virtual?.label ?? id;

  const [items, setItems] = useState<Item[] | null>(null);
  const [tags, setTags] = useState<{ name: string; count: number }[]>([]);
  const [tag, setTag] = useState("");
  const [hasMore, setHasMore] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);

  const baseQuery = shelf ? `type=${id}` : virtual?.query ?? "";

  const load = useCallback(
    async (offset = 0) => {
      const q = `${baseQuery}${tag ? `&tag=${encodeURIComponent(tag)}` : ""}&limit=${PAGE}&offset=${offset}`;
      const d = await fetchJson<{ items: Item[] }>(`/api/items?${q}`);
      setItems((prev) => (offset && prev ? [...prev, ...d.items] : d.items));
      setHasMore(d.items.length === PAGE);
    },
    [baseQuery, tag]
  );

  useEffect(() => {
    setItems(null);
    load().catch(() => setItems([]));
  }, [load]);

  useEffect(() => {
    if (!shelf) return;
    fetchJson<{ tags: { name: string; count: number }[] }>(`/api/tags?type=${id}`)
      .then((d) => setTags(d.tags.filter((t) => t.count > 1).slice(0, 20)))
      .catch(() => {});
  }, [id, shelf]);

  useLiveItems(
    useCallback((fn) => setItems((prev) => (prev ? fn(prev) : prev)), []),
    {
      keep: (it) =>
        id === "archive" ? !!it.archived_at : id === "review" ? it.needs_review === true : it.item_type === id,
      reload: () => load().catch(() => {}),
    }
  );

  return (
    <>
      <TopBar>
        <IconButton
          label="Back"
          icon={ArrowLeft}
          onClick={() => (window.history.length > 1 ? router.back() : router.push("/"))}
        />
        <div className="flex-1" />
        <IconButton label="Search" icon={Search} href={shelf ? `/search?type=${id}` : "/search"} />
      </TopBar>
      <Page>
        <PageHeader title={title} meta={items ? countLabel(items.length) + (hasMore ? "+" : "") : " "} />

        {tags.length > 0 && (
          <div className="mb-5">
            <ChipRow>
              <Chip pressed={!tag} onClick={() => setTag("")}>
                All
              </Chip>
              {tags.map((t) => (
                <Chip key={t.name} pressed={tag === t.name} count={t.count} onClick={() => setTag(tag === t.name ? "" : t.name)}>
                  {t.name}
                </Chip>
              ))}
            </ChipRow>
          </div>
        )}

        {!items ? (
          <GridSkeleton />
        ) : items.length === 0 ? (
          <EmptyState
            icon={id === "archive" ? Archive : id === "review" ? CheckCheck : shelf?.icon ?? Archive}
            title={tag ? "Nothing with this topic" : "Nothing on this shelf yet"}
            text={tag ? "Clear the filter to see the whole shelf." : virtual?.empty ?? "Forward a link or post to the bot to save it here."}
          />
        ) : (
          <>
            <MasonryGrid>
              {items.map((it) => (
                <ItemCard key={it.id} item={it} showMeta={!shelf} />
              ))}
            </MasonryGrid>
            {hasMore && (
              <div className="flex justify-center pt-6">
                <Button
                  variant="secondary"
                  disabled={loadingMore}
                  onClick={async () => {
                    setLoadingMore(true);
                    await load(items.length).catch(() => {});
                    setLoadingMore(false);
                  }}
                >
                  {loadingMore ? "Loading…" : "Show more"}
                </Button>
              </div>
            )}
          </>
        )}
      </Page>
    </>
  );
}
