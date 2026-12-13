"use client";

import Link from "next/link";
import { OpenInSafari } from "@/components/OpenInSafari";
import { useCallback, useEffect, useState } from "react";
import { Archive, ChevronRight, Send } from "lucide-react";
import { SHELVES, countLabel, plural, type ShelfDef } from "@/lib/shelves";
import { Dot, EmptyState, ICON, IconButton, Page, SearchLink, SectionLabel, Skeleton, TopBar } from "@/components/ui";
import { GridSkeleton, ItemCard, MasonryGrid } from "@/components/ItemCard";
import { fetchJson, useLiveItems, type Item } from "@/components/library";

interface ShelvesResponse {
  shelves: Record<string, { count: number; covers: string[] }>;
  review: number;
  archived: number;
}

function ShelfCard({ shelf, count, covers }: { shelf: ShelfDef; count: number; covers: string[] }) {
  const Icon = shelf.icon;
  const mosaic = covers.length >= 3;
  return (
    <Link href={`/shelf/${shelf.id}`} className="group flex flex-col gap-2">
      <div
        className={
          "aspect-square rounded-ds-xl overflow-hidden bg-fill shadow-card grid gap-[2px] transition-transform duration-150 ease-ds group-hover:scale-[.985] " +
          (mosaic ? "grid-cols-[2fr_1fr] grid-rows-2" : "")
        }
      >
        {covers.length === 0 ? (
          <div className="grid place-items-center text-ink-muted">
            <Icon size={28} {...ICON} />
          </div>
        ) : (
          (mosaic ? covers.slice(0, 3) : covers.slice(0, 1)).map((src, i) => (
            <div key={i} className={"min-w-0 min-h-0 bg-fill-strong " + (mosaic && i === 0 ? "row-span-2" : "")}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={src} alt="" loading="lazy" className="w-full h-full object-cover block" />
            </div>
          ))
        )}
      </div>
      <div>
        <p className="text-[15px] leading-5 font-semibold text-ink truncate">{shelf.label}</p>
        <p className="text-caption text-ink-muted">{count ? countLabel(count) : "Пусто"}</p>
      </div>
    </Link>
  );
}

export default function HomePage() {
  const [shelves, setShelves] = useState<ShelvesResponse | null>(null);
  const [recent, setRecent] = useState<Item[] | null>(null);
  const [error, setError] = useState(false);

  const load = useCallback(() => {
    fetchJson<ShelvesResponse>("/api/shelves")
      .then(setShelves)
      .catch(() => setError(true));
    fetchJson<{ items: Item[] }>("/api/items?limit=30")
      .then((d) => setRecent(d.items))
      .catch(() => setError(true));
  }, []);

  useEffect(load, [load]);
  useLiveItems(
    useCallback((fn) => setRecent((prev) => (prev ? fn(prev) : prev)), []),
    { keep: (it) => !it.archived_at, reload: load }
  );

  const total = shelves ? Object.values(shelves.shelves).reduce((n, s) => n + s.count, 0) : 0;
  const ordered = shelves
    ? [...SHELVES].sort((a, b) => Number(!shelves.shelves[a.id]?.count) - Number(!shelves.shelves[b.id]?.count))
    : SHELVES;

  return (
    <>
      <TopBar>
        <SearchLink />
        <IconButton
          label={shelves?.archived ? `Архив · ${shelves.archived}` : "Архив"}
          icon={Archive}
          variant="plain"
          href="/shelf/archive"
        />
      </TopBar>
      <Page>
        <div className="pt-4 pb-2">
          <h1 className="text-title text-ink">Библиотека</h1>
          <p className="text-caption text-ink-muted">{shelves ? countLabel(total) : " "}</p>
        </div>

        {shelves && shelves.review > 0 && (
          <Link
            href="/shelf/review"
            className="mt-4 flex items-center gap-3 h-14 px-4 rounded-ds-lg bg-fill hover:bg-fill-strong transition-colors duration-150"
          >
            <Dot />
            <span className="flex-1 text-body text-ink">
              Проверить полку у {shelves.review} {plural(shelves.review, ["записи", "записей", "записей"])}
            </span>
            <ChevronRight size={20} {...ICON} className="text-ink-muted" />
          </Link>
        )}

        <OpenInSafari />

        <SectionLabel>Полки</SectionLabel>
        <div className="grid grid-cols-2 sm:grid-cols-3 min-[960px]:grid-cols-4 xl:grid-cols-7 gap-x-4 gap-y-5">
          {shelves
            ? ordered.map((s) => (
                <ShelfCard
                  key={s.id}
                  shelf={s}
                  count={shelves.shelves[s.id]?.count ?? 0}
                  covers={shelves.shelves[s.id]?.covers ?? []}
                />
              ))
            : SHELVES.map((s) => (
                <div key={s.id} className="space-y-2">
                  <Skeleton className="aspect-square rounded-ds-xl" />
                  <Skeleton className="h-4 w-20 rounded-pill" />
                </div>
              ))}
        </div>

        <SectionLabel>Недавнее</SectionLabel>
        {error && !recent ? (
          <EmptyState icon={Send} title="Не удалось загрузить" text="Проверьте соединение и обновите страницу." />
        ) : !recent ? (
          <GridSkeleton />
        ) : recent.length === 0 ? (
          <EmptyState icon={Send} title="Пока пусто" text="Перешлите ссылку или пост боту — он разложит его по полкам." />
        ) : (
          <MasonryGrid>
            {recent.map((it) => (
              <ItemCard key={it.id} item={it} />
            ))}
          </MasonryGrid>
        )}
      </Page>
    </>
  );
}
