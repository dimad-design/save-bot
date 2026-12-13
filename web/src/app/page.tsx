"use client";

import Link from "next/link";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Archive, ChevronRight, Send, X } from "lucide-react";
import { SHELVES, countLabel } from "@/lib/shelves";
import { Button, cx, Dot, EmptyState, ICON, IconButton, Skeleton } from "@/components/ui";
import { GridSkeleton, ItemCard, MasonryGrid } from "@/components/ItemCard";
import { OpenInSafari } from "@/components/OpenInSafari";
import { fetchJson, useLiveItems, type Item } from "@/components/library";

const PAGE = 40;
const TAB_KEY = "savelib.homeTab";

interface ShelvesResponse {
  shelves: Record<string, { count: number; covers: string[] }>;
  review: number;
  archived: number;
}

interface Topic {
  name: string;
  count: number;
  covers: string[];
}

interface Tab {
  id: string;
  label: string;
}

/* ---------- topic collection card ---------- */

function TopicCard({ topic, selected, onClick }: { topic: Topic; selected: boolean; onClick: () => void }) {
  const [a, b, c] = topic.covers;
  const cell = (src?: string) =>
    src ? (
      // eslint-disable-next-line @next/next/no-img-element
      <img src={src} alt="" loading="lazy" className="block w-full h-full object-cover" />
    ) : (
      <div className="w-full h-full bg-fill-strong" />
    );
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={selected}
      className="group w-[168px] shrink-0 snap-start text-left"
    >
      <div
        className={cx(
          "h-[120px] grid grid-cols-[2fr_1fr] grid-rows-2 gap-[2px] overflow-hidden rounded-ds-md bg-fill transition duration-150 ease-ds group-active:scale-[.98]",
          selected && "ring-2 ring-ink ring-offset-2 ring-offset-bg"
        )}
      >
        <div className="row-span-2 min-w-0 min-h-0">{cell(a)}</div>
        <div className="min-w-0 min-h-0">{cell(b ?? a)}</div>
        <div className="min-w-0 min-h-0">{cell(c ?? b ?? a)}</div>
      </div>
      <p className="mt-2 text-[15px] leading-5 font-semibold text-ink truncate">#{topic.name}</p>
      <p className="text-caption text-ink-muted">{countLabel(topic.count)}</p>
    </button>
  );
}

function TopicRow({
  type,
  selected,
  onSelect,
}: {
  type: string;
  selected: string;
  onSelect: (name: string) => void;
}) {
  const [topics, setTopics] = useState<Topic[] | null>(null);
  useEffect(() => {
    fetchJson<{ topics: Topic[] }>(`/api/topics?type=${type}`)
      .then((d) => setTopics(d.topics))
      .catch(() => setTopics([]));
  }, [type]);

  if (topics && topics.length === 0) return null;
  return (
    <div className="flex gap-3 overflow-x-auto overscroll-x-contain no-scrollbar snap-x -mx-4 px-4 md:-mx-8 md:px-8 scroll-px-4 pb-5">
      {topics
        ? topics.map((t) => (
            <TopicCard
              key={t.name}
              topic={t}
              selected={selected === t.name}
              onClick={() => onSelect(selected === t.name ? "" : t.name)}
            />
          ))
        : [0, 1, 2].map((i) => (
            <div key={i} className="w-[168px] shrink-0 space-y-2">
              <Skeleton className="h-[120px] rounded-ds-md" />
              <Skeleton className="h-4 w-24 rounded-pill" />
            </div>
          ))}
    </div>
  );
}

/* ---------- one feed (a pane of the pager) ---------- */

/**
 * The active feed scrolls with the document (iOS home-screen apps clip fixed
 * layers short of the bottom edge, document content they draw edge to edge).
 * Inactive feeds are a screen tall, held where the viewport is (--sy) and
 * showing the spot you left them at, so a swipe reveals them in place.
 */
function Feed({
  type,
  active,
  awake,
  review,
  savedY,
}: {
  type: string;
  active: boolean;
  awake: boolean;
  review: number;
  savedY: number;
}) {
  const sentinelRef = useRef<HTMLDivElement>(null);
  const [tag, setTag] = useState("");
  const [items, setItems] = useState<Item[] | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [error, setError] = useState(false);
  const loading = useRef(false);

  const load = useCallback(
    async (offset = 0) => {
      if (loading.current && offset) return;
      loading.current = true;
      const p = new URLSearchParams({ limit: String(PAGE), offset: String(offset) });
      if (type !== "all") p.set("type", type);
      if (tag) p.set("tag", tag);
      try {
        const d = await fetchJson<{ items: Item[] }>(`/api/items?${p}`);
        setItems((prev) => (offset && prev ? [...prev, ...d.items] : d.items));
        setHasMore(d.items.length === PAGE);
        setError(false);
      } catch {
        setError(true);
      } finally {
        loading.current = false;
      }
    },
    [type, tag]
  );

  const [woke, setWoke] = useState(awake);
  useEffect(() => {
    if (awake) setWoke(true);
  }, [awake]);

  useEffect(() => {
    if (!woke) return;
    setItems(null);
    load(0);
  }, [woke, load]);

  useLiveItems(
    useCallback((fn) => setItems((prev) => (prev ? fn(prev) : prev)), []),
    {
      keep: (it) => !it.archived_at && (type === "all" || it.item_type === type) && (!tag || it.tags.includes(tag)),
      reload: () => load(0),
    }
  );

  // Infinite scroll (only the active feed is on screen).
  useEffect(() => {
    const el = sentinelRef.current;
    if (!el || !hasMore || !active) return;
    const io = new IntersectionObserver(
      (entries) => entries[0].isIntersecting && items && load(items.length),
      { rootMargin: "1000px 0px" }
    );
    io.observe(el);
    return () => io.disconnect();
  }, [hasMore, items, load, active]);

  const chooseTag = (t: string) => {
    setTag(t);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  return (
    <div
      aria-hidden={!active}
      className={cx("w-full shrink-0 snap-start snap-always", !active && "h-[100lvh] overflow-hidden")}
      style={!active ? { transform: "translateY(var(--sy, 0px))" } : undefined}
    >
      <div
        className="max-w-page mx-auto px-4 md:px-8 pt-[calc(var(--top)+72px)] pb-nav"
        style={!active && savedY ? { transform: `translateY(${-savedY}px)` } : undefined}
      >
        {woke && (
          <>
            {type === "all" && review > 0 && (
              <Link
                href="/shelf/review"
                className="mb-4 flex items-center gap-3 h-12 px-4 rounded-ds-lg bg-fill hover:bg-fill-strong transition-colors duration-150"
              >
                <Dot />
                <span className="flex-1 text-body text-ink">
                  {review} {review === 1 ? "item needs" : "items need"} a shelf
                </span>
                <ChevronRight size={20} {...ICON} className="text-ink-muted" />
              </Link>
            )}
            {type === "all" && <OpenInSafari />}

            <TopicRow type={type} selected={tag} onSelect={chooseTag} />

            {tag && (
              <div className="flex items-center gap-2 mb-3">
                <button
                  type="button"
                  onClick={() => chooseTag("")}
                  className="inline-flex items-center gap-1.5 h-control-sm pl-3 pr-2 rounded-pill bg-primary text-primary-on text-label"
                >
                  #{tag}
                  <X size={14} {...ICON} />
                </button>
              </div>
            )}
          </>
        )}

        {error && !items ? (
          <EmptyState
            icon={Send}
            title="Couldn’t load your library"
            text="Check your connection and try again."
            action={
              <Button variant="soft" onClick={() => load(0)}>
                Try again
              </Button>
            }
          />
        ) : !items ? (
          <GridSkeleton />
        ) : items.length === 0 ? (
          <EmptyState
            icon={Send}
            title={type === "all" ? "Your library is empty" : "Nothing on this shelf yet"}
            text="Forward a link or post to the bot to save it here."
          />
        ) : (
          <MasonryGrid>
            {items.map((it) => (
              <ItemCard key={it.id} item={it} />
            ))}
          </MasonryGrid>
        )}
        <div ref={sentinelRef} className="h-px" />
      </div>
    </div>
  );
}

/* ---------- page ---------- */

export default function HomePage() {
  const [shelves, setShelves] = useState<ShelvesResponse | null>(null);
  const [active, setActive] = useState(0);
  const [lit, setLit] = useState(0); // tab highlighted while swiping
  const [headerHidden, setHeaderHidden] = useState(false);
  const [savedY, setSavedY] = useState<Record<number, number>>({});
  const pagerRef = useRef<HTMLDivElement>(null);
  const tabsRef = useRef<HTMLDivElement>(null);
  const activeRef = useRef(0);
  const restoreY = useRef<number | null>(null);
  const settleTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const restored = useRef(false);

  const loadShelves = useCallback(() => {
    fetchJson<ShelvesResponse>("/api/shelves")
      .then(setShelves)
      .catch(() => {});
  }, []);
  useEffect(loadShelves, [loadShelves]);
  useLiveItems(useCallback(() => {}, []), { reload: loadShelves });

  const tabs: Tab[] = [
    { id: "all", label: "All" },
    ...(shelves ? SHELVES.filter((s) => shelves.shelves[s.id]?.count) : []).map((s) => ({ id: s.id, label: s.label })),
  ];

  // Inactive feeds follow the viewport; the header hides on scroll down.
  useEffect(() => {
    let lastY = window.scrollY;
    let frame = 0;
    const onScroll = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const y = window.scrollY;
        pagerRef.current?.style.setProperty("--sy", `${y}px`);
        if (y < 40) setHeaderHidden(false);
        else if (y > lastY + 6) setHeaderHidden(true);
        else if (y < lastY - 6) setHeaderHidden(false);
        lastY = y;
      });
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", onScroll);
    };
  }, []);

  const settle = (i: number) => {
    const prev = activeRef.current;
    if (i === prev) return;
    const y = window.scrollY;
    setSavedY((m) => {
      restoreY.current = m[i] ?? 0;
      return { ...m, [prev]: y };
    });
    activeRef.current = i;
    setActive(i);
  };

  // Same frame as the swap: jump the document to where the new feed was.
  useLayoutEffect(() => {
    if (restoreY.current === null) return;
    window.scrollTo(0, restoreY.current);
    pagerRef.current?.style.setProperty("--sy", `${restoreY.current}px`);
    restoreY.current = null;
  }, [active]);

  // Back on Home: the tab you were on.
  useLayoutEffect(() => {
    if (!shelves || restored.current) return;
    restored.current = true;
    const saved = sessionStorage.getItem(TAB_KEY);
    const i = saved ? tabs.findIndex((t) => t.id === saved) : -1;
    if (i > 0 && pagerRef.current) {
      pagerRef.current.scrollLeft = i * pagerRef.current.clientWidth;
      activeRef.current = i;
      setActive(i);
      setLit(i);
    }
  }, [shelves]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!restored.current) return;
    sessionStorage.setItem(TAB_KEY, tabs[active]?.id ?? "all");
    setHeaderHidden(false);
  }, [active]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const tab = tabsRef.current?.children[lit] as HTMLElement | undefined;
    tab?.scrollIntoView({ behavior: "smooth", inline: "center", block: "nearest" });
  }, [lit]);

  const goTo = (i: number) => {
    const pager = pagerRef.current;
    if (!pager) return;
    if (i === active) {
      window.scrollTo({ top: 0, behavior: "smooth" });
      return;
    }
    pager.scrollTo({ left: i * pager.clientWidth, behavior: "smooth" });
  };

  const onPagerScroll = () => {
    const pager = pagerRef.current;
    if (!pager) return;
    const at = () => Math.round(pager.scrollLeft / pager.clientWidth);
    setLit(at());
    clearTimeout(settleTimer.current);
    settleTimer.current = setTimeout(() => {
      if (Math.abs(pager.scrollLeft - at() * pager.clientWidth) < 2) settle(at());
    }, 90);
  };

  return (
    <>
      <header
        className={cx(
          "fixed inset-x-0 top-0 z-20 pt-[var(--top)] pb-3 bg-gradient-to-b from-bg from-70% to-transparent transition-transform duration-300 ease-ds",
          headerHidden && "-translate-y-full"
        )}
      >
        <div className="max-w-page mx-auto h-12 pl-4 pr-2 md:pl-8 md:pr-6 flex items-center gap-2">
          <div
            ref={tabsRef}
            role="tablist"
            aria-label="Shelves"
            className="flex-1 min-w-0 flex gap-5 overflow-x-auto no-scrollbar -ml-4 pl-4 md:-ml-8 md:pl-8"
          >
            {tabs.map((t, i) => (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={i === lit}
                onClick={() => goTo(i)}
                className={cx(
                  "shrink-0 h-10 text-[17px] leading-none font-semibold whitespace-nowrap transition-colors duration-200",
                  i === lit ? "text-ink" : "text-ink-muted hover:text-ink-secondary"
                )}
              >
                {t.label}
              </button>
            ))}
          </div>
          <IconButton
            label={shelves?.archived ? `Archive · ${shelves.archived}` : "Archive"}
            icon={Archive}
            variant="plain"
            href="/shelf/archive"
          />
        </div>
      </header>

      <div
        ref={pagerRef}
        onScroll={onPagerScroll}
        className="flex items-start overflow-x-auto overflow-y-hidden snap-x snap-mandatory no-scrollbar overscroll-x-contain min-h-[100lvh]"
      >
        {tabs.map((t, i) => (
          <Feed
            key={t.id}
            type={t.id}
            active={i === active}
            awake={Math.abs(i - lit) <= 1 || i === active}
            review={shelves?.review ?? 0}
            savedY={savedY[i] ?? 0}
          />
        ))}
      </div>
    </>
  );
}
