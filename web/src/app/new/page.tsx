"use client";

import { useCallback, useEffect, useState } from "react";
import { Inbox, Link2 } from "lucide-react";
import { SHELF_BY_ID, formatCounts, hostOf, relativeDate } from "@/lib/shelves";
import { Dot, EmptyState, ICON, Page, Skeleton, TopBar } from "@/components/ui";
import { fetchJson, useLibrary, useLiveItems, type Item } from "@/components/library";

interface Entry {
  id: string;
  kind: string;
  text: string | null;
  source_url: string | null;
  source_name: string | null;
  created_at: string;
  items: Item[];
}

function Thumb({ item, size }: { item: Item; size: "sm" | "lg" }) {
  const src = item.thumb_url || (item.kind === "image" ? item.media_url : null);
  const Icon = SHELF_BY_ID[item.item_type]?.icon ?? Link2;
  return (
    <div
      className={
        "relative shrink-0 overflow-hidden bg-fill grid place-items-center text-ink-muted " +
        (size === "sm" ? "h-14 w-14 rounded-ds-sm" : "aspect-square w-full rounded-ds-sm")
      }
    >
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt="" loading="lazy" className="w-full h-full object-cover" />
      ) : (
        <Icon size={size === "sm" ? 20 : 24} {...ICON} />
      )}
      {item.needs_review && (
        <span className="absolute top-1.5 right-1.5">
          <Dot />
        </span>
      )}
    </div>
  );
}

function SingleRow({ item }: { item: Item }) {
  const { openItem } = useLibrary();
  const shelf = SHELF_BY_ID[item.item_type];
  return (
    <button
      type="button"
      onClick={() => openItem(item)}
      className="w-full flex items-center gap-3 py-2 text-left rounded-ds-md hover:bg-fill transition-colors duration-150 -mx-2 px-2"
    >
      <Thumb item={item} size="sm" />
      <div className="min-w-0 flex-1">
        <p className="text-[15px] leading-5 font-medium text-ink truncate">
          {item.title || hostOf(item.source_url) || "Без названия"}
        </p>
        <p className="text-caption text-ink-muted truncate">
          {[shelf?.label, item.author || hostOf(item.source_url) || item.source_platform].filter(Boolean).join(" · ")}
        </p>
      </div>
    </button>
  );
}

function CaptureBlock({ entry }: { entry: Entry }) {
  const { openItem } = useLibrary();
  const counts: Record<string, number> = {};
  entry.items.forEach((it) => (counts[it.item_type] = (counts[it.item_type] ?? 0) + 1));
  const source = entry.source_name || hostOf(entry.source_url);
  const firstLine = (entry.text || "").split("\n").find((l) => l.trim()) ?? "";
  return (
    <div className="rounded-ds-lg bg-fill p-4 space-y-3">
      <div className="space-y-0.5">
        <p className="text-[15px] leading-5 font-semibold text-ink">Разложил: {formatCounts(counts)}</p>
        {(source || firstLine) && (
          <p className="text-caption text-ink-muted line-clamp-2">
            {source ? `${source}${firstLine ? " · " : ""}` : ""}
            {firstLine}
          </p>
        )}
      </div>
      <div className="flex gap-3 overflow-x-auto no-scrollbar -mx-4 px-4">
        {entry.items.map((it) => (
          <button key={it.id} type="button" onClick={() => openItem(it)} className="w-32 shrink-0 text-left space-y-1.5">
            <Thumb item={it} size="lg" />
            <p className="text-caption text-ink line-clamp-2">{it.title || hostOf(it.source_url)}</p>
            <p className="text-micro font-normal text-ink-muted">{SHELF_BY_ID[it.item_type]?.label}</p>
          </button>
        ))}
      </div>
    </div>
  );
}

export default function NewPage() {
  const [entries, setEntries] = useState<Entry[] | null>(null);

  const load = useCallback(() => {
    fetchJson<{ entries: Entry[] }>("/api/captures?limit=40")
      .then((d) => setEntries(d.entries))
      .catch(() => setEntries([]));
  }, []);
  useEffect(load, [load]);

  useLiveItems(
    useCallback(
      (fn) =>
        setEntries((prev) =>
          prev ? prev.map((e) => ({ ...e, items: fn(e.items) })).filter((e) => e.items.length > 0) : prev
        ),
      []
    ),
    { keep: (it) => !it.archived_at, reload: load }
  );

  const groups: { day: string; entries: Entry[] }[] = [];
  for (const e of entries ?? []) {
    const day = relativeDate(e.created_at);
    const last = groups[groups.length - 1];
    if (last && last.day === day) last.entries.push(e);
    else groups.push({ day, entries: [e] });
  }

  return (
    <>
      <TopBar>
        <h1 className="text-headline text-ink">Новое</h1>
      </TopBar>
      <Page>
        <div className="max-w-2xl">
          {!entries ? (
            <div className="space-y-3 pt-4">
              {Array.from({ length: 6 }).map((_, i) => (
                <div key={i} className="flex items-center gap-3">
                  <Skeleton className="h-14 w-14 rounded-ds-sm" />
                  <div className="flex-1 space-y-2">
                    <Skeleton className="h-4 w-3/5 rounded-pill" />
                    <Skeleton className="h-3 w-2/5 rounded-pill" />
                  </div>
                </div>
              ))}
            </div>
          ) : entries.length === 0 ? (
            <EmptyState icon={Inbox} title="Пока ничего" text="Перешлите боту ссылку, пост или подборку — здесь появится, что он разложил." />
          ) : (
            groups.map((g) => (
              <section key={g.day}>
                <h2 className="text-caption text-ink-muted mt-6 mb-2">{g.day}</h2>
                <div className="space-y-1">
                  {g.entries.map((e) =>
                    e.items.length > 1 ? (
                      <div key={e.id} className="py-1">
                        <CaptureBlock entry={e} />
                      </div>
                    ) : (
                      <SingleRow key={e.id} item={e.items[0]} />
                    )
                  )}
                </div>
              </section>
            ))
          )}
        </div>
      </Page>
    </>
  );
}
