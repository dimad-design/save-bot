"use client";

import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Clock, Hash, Search, SearchX, X } from "lucide-react";
import { countLabel } from "@/lib/shelves";
import { Badge, cx, EmptyState, ICON, IconButton, Skeleton } from "@/components/ui";
import { GridSkeleton, ItemCard, MasonryGrid } from "@/components/ItemCard";
import { fetchJson, useLiveItems, type Item } from "@/components/library";

const RECENTS_KEY = "savelib.recentSearches";
const LIMIT = 60;

interface Topic {
  name: string;
  count: number;
  covers: string[];
}

function readRecents(): string[] {
  try {
    return JSON.parse(localStorage.getItem(RECENTS_KEY) || "[]");
  } catch {
    return [];
  }
}

/** Keeps the bottom bar above the iOS keyboard. */
function useKeyboardInset() {
  const [inset, setInset] = useState(0);
  useEffect(() => {
    const vv = window.visualViewport;
    if (!vv) return;
    // Measured against the tallest viewport seen (keyboard closed), not
    // innerHeight, which iOS home-screen apps report short.
    let base = vv.height;
    const update = () => {
      base = Math.max(base, vv.height);
      const k = base - vv.height - vv.offsetTop;
      setInset(k > 40 ? k : 0);
    };
    update();
    vv.addEventListener("resize", update);
    vv.addEventListener("scroll", update);
    return () => {
      vv.removeEventListener("resize", update);
      vv.removeEventListener("scroll", update);
    };
  }, []);
  return inset;
}

function TopicRowItem({ topic, onClick }: { topic: Topic; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="w-full flex items-center gap-3 py-2 -mx-2 px-2 rounded-ds-md text-left hover:bg-fill transition-colors duration-150"
    >
      <div className="h-12 w-12 shrink-0 overflow-hidden rounded-ds-sm bg-fill grid place-items-center text-ink-muted">
        {topic.covers[0] ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={topic.covers[0]} alt="" loading="lazy" className="w-full h-full object-cover" />
        ) : (
          <Hash size={20} {...ICON} />
        )}
      </div>
      <div className="min-w-0 flex-1">
        <p className="text-[15px] leading-5 font-medium text-ink truncate">#{topic.name}</p>
        <p className="text-caption text-ink-muted">{countLabel(topic.count)}</p>
      </div>
    </button>
  );
}

function TopicSkeleton() {
  return (
    <div className="space-y-3 pt-2">
      {[0, 1, 2, 3, 4].map((i) => (
        <div key={i} className="flex items-center gap-3">
          <Skeleton className="h-12 w-12 rounded-ds-sm" />
          <div className="space-y-1.5">
            <Skeleton className="h-4 w-32 rounded-pill" />
            <Skeleton className="h-3 w-16 rounded-pill" />
          </div>
        </div>
      ))}
    </div>
  );
}

function SearchScreen() {
  const router = useRouter();
  const sp = useSearchParams();
  const inputRef = useRef<HTMLInputElement>(null);
  const pagerRef = useRef<HTMLDivElement>(null);
  const keyboard = useKeyboardInset();

  const [query, setQuery] = useState(sp.get("q") ?? "");
  const [debounced, setDebounced] = useState(query.trim());
  const [tag, setTag] = useState(sp.get("tag") ?? "");
  const type = sp.get("type") ?? "";
  const [tab, setTab] = useState(0);
  const [items, setItems] = useState<Item[] | null>(null);
  const [mode, setMode] = useState<"feed" | "fts" | "hybrid">("feed");
  const [topics, setTopics] = useState<Topic[] | null>(null);
  const [suggestions, setSuggestions] = useState<Topic[] | null>(null);
  const [recents, setRecents] = useState<string[]>([]);
  const [recentsOpen, setRecentsOpen] = useState(false);

  useEffect(() => setRecents(readRecents()), []);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(query.trim()), 260);
    return () => clearTimeout(t);
  }, [query]);

  useEffect(() => {
    const p = new URLSearchParams();
    if (debounced) p.set("q", debounced);
    if (tag) p.set("tag", tag);
    if (type) p.set("type", type);
    router.replace(`/search${p.size ? `?${p}` : ""}`, { scroll: false });
  }, [debounced, tag, type, router]);

  const remember = useCallback((q: string) => {
    const v = q.trim();
    if (!v) return;
    const next = [v, ...readRecents().filter((r) => r.toLowerCase() !== v.toLowerCase())].slice(0, 12);
    localStorage.setItem(RECENTS_KEY, JSON.stringify(next));
    setRecents(next);
  }, []);

  // A query you stayed on is worth remembering.
  useEffect(() => {
    if (!debounced) return;
    const t = setTimeout(() => remember(debounced), 1500);
    return () => clearTimeout(t);
  }, [debounced, remember]);

  const active = Boolean(debounced || tag);

  useEffect(() => {
    fetchJson<{ topics: Topic[] }>("/api/topics?type=all")
      .then((d) => setSuggestions(d.topics))
      .catch(() => setSuggestions([]));
  }, []);

  const loadItems = useCallback(async () => {
    if (!active) return setItems(null);
    const p = new URLSearchParams({ limit: String(LIMIT) });
    if (debounced) p.set("q", debounced);
    if (tag) p.set("tag", tag);
    if (type) p.set("type", type);
    setItems(null);
    const d = await fetchJson<{ items: Item[]; mode: "feed" | "fts" | "hybrid" }>(`/api/items?${p}`);
    setItems(d.items);
    setMode(d.mode);
  }, [active, debounced, tag, type]);

  useEffect(() => {
    loadItems().catch(() => setItems([]));
  }, [loadItems]);

  useEffect(() => {
    if (!debounced) return setTopics(null);
    setTopics(null);
    fetchJson<{ topics: Topic[] }>(`/api/topics?q=${encodeURIComponent(debounced)}`)
      .then((d) => setTopics(d.topics))
      .catch(() => setTopics([]));
  }, [debounced]);

  useLiveItems(
    useCallback((fn) => setItems((prev) => (prev ? fn(prev) : prev)), []),
    { keep: (it) => !it.archived_at, reload: () => loadItems().catch(() => {}) }
  );

  const goTab = (i: number) => {
    const pager = pagerRef.current;
    if (pager) pager.scrollTo({ left: i * pager.clientWidth, behavior: "smooth" });
  };

  const pickTopic = (name: string) => {
    setTag(name);
    setQuery("");
    setDebounced("");
    setRecentsOpen(false);
    goTab(0);
    inputRef.current?.blur();
  };

  const pickRecent = (q: string) => {
    setQuery(q);
    setDebounced(q);
    setTag("");
    setRecentsOpen(false);
  };

  const exit = () => {
    if (window.history.length > 1) router.back();
    else router.push("/");
  };

  const showTopicsTab = Boolean(debounced);
  useEffect(() => {
    if (!showTopicsTab) setTab(0);
  }, [showTopicsTab]);

  return (
    <div className="app-screen bg-bg flex flex-col">
      {/* top */}
      <div className="shrink-0 pt-[env(safe-area-inset-top)]">
        <div className="max-w-page mx-auto h-14 px-2 md:px-6 flex items-center gap-2">
          <IconButton label="Recent searches" icon={Clock} variant="plain" onClick={() => setRecentsOpen(true)} />
          {active && (
            <div role="tablist" className="flex-1 flex justify-center gap-6">
              {["Items", ...(showTopicsTab ? ["Topics"] : [])].map((label, i) => (
                <button
                  key={label}
                  type="button"
                  role="tab"
                  aria-selected={tab === i}
                  onClick={() => goTab(i)}
                  className={cx(
                    "h-10 text-[17px] font-semibold transition-colors duration-200",
                    tab === i ? "text-ink" : "text-ink-muted"
                  )}
                >
                  {label}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* body */}
      {!active ? (
        <div className="flex-1 overflow-y-auto">
          <div className="max-w-[680px] mx-auto px-4 pt-6 pb-40">
            <h1 className="text-title text-ink">Find it again</h1>
            <p className="mt-1 text-caption text-ink-muted">Describe what was in the picture or what the link was about.</p>
            <p className="mt-8 mb-2 text-label text-ink-secondary">Topics</p>
            {suggestions ? (
              suggestions.map((t) => <TopicRowItem key={t.name} topic={t} onClick={() => pickTopic(t.name)} />)
            ) : (
              <TopicSkeleton />
            )}
          </div>
        </div>
      ) : (
        <div
          ref={pagerRef}
          onScroll={(e) => setTab(Math.round(e.currentTarget.scrollLeft / e.currentTarget.clientWidth))}
          className="flex-1 min-h-0 flex overflow-x-auto overflow-y-hidden snap-x snap-mandatory no-scrollbar overscroll-x-contain"
        >
          <div className="h-full w-full shrink-0 snap-start overflow-y-auto">
            <div className="max-w-page mx-auto px-4 md:px-8 pt-2 pb-40">
              {tag && (
                <div className="mb-3">
                  <button
                    type="button"
                    onClick={() => setTag("")}
                    className="inline-flex items-center gap-1.5 h-control-sm pl-3 pr-2 rounded-pill bg-primary text-primary-on text-label"
                  >
                    #{tag}
                    <X size={14} {...ICON} />
                  </button>
                </div>
              )}
              {!items ? (
                <GridSkeleton />
              ) : items.length === 0 ? (
                <EmptyState
                  icon={SearchX}
                  title="Nothing found"
                  text="Try describing what was in the picture or what the link was about."
                />
              ) : (
                <>
                  <div className="flex items-center gap-2 pb-3 text-caption text-ink-muted">
                    <span>{items.length === LIMIT ? `${LIMIT}+` : items.length} results</span>
                    {mode === "hybrid" && <Badge tone="signal">Smart search</Badge>}
                  </div>
                  <MasonryGrid>
                    {items.map((it) => (
                      <ItemCard key={it.id} item={it} showMeta />
                    ))}
                  </MasonryGrid>
                </>
              )}
            </div>
          </div>
          {showTopicsTab && (
            <div className="h-full w-full shrink-0 snap-start overflow-y-auto">
              <div className="max-w-[680px] mx-auto px-4 pt-2 pb-40">
                {!topics ? (
                  <TopicSkeleton />
                ) : topics.length === 0 ? (
                  <EmptyState icon={Hash} title="No topics" text="No topic matches this search." />
                ) : (
                  topics.map((t) => <TopicRowItem key={t.name} topic={t} onClick={() => pickTopic(t.name)} />)
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {/* bottom input */}
      <div
        className="fixed inset-x-0 bottom-edge z-30 px-4 pt-6 bg-gradient-to-t from-bg via-bg/90 to-transparent transition-[padding] duration-150"
        style={{
          paddingBottom: keyboard ? 8 : undefined,
          transform: keyboard ? `translateY(-${keyboard}px)` : undefined,
        }}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            remember(query);
            setDebounced(query.trim());
            inputRef.current?.blur();
          }}
          className={cx("max-w-[680px] mx-auto flex items-center gap-2", !keyboard && "pb-edge")}
        >
          <label className="flex-1 min-w-0 flex items-center gap-2 h-14 px-4 rounded-pill bg-glass backdrop-blur-glass shadow-float text-ink-muted">
            <Search size={20} {...ICON} className="shrink-0" />
            <input
              ref={inputRef}
              type="search"
              enterKeyHint="search"
              value={query}
              autoFocus={!sp.get("tag")}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search for anything"
              aria-label="Search"
              style={{ outline: "none" }}
              className="flex-1 min-w-0 bg-transparent text-[17px] text-ink placeholder:text-ink-muted outline-none [&::-webkit-search-cancel-button]:hidden"
            />
            {query && (
              <button
                type="button"
                aria-label="Clear"
                onClick={() => {
                  setQuery("");
                  inputRef.current?.focus();
                }}
                className="grid place-items-center h-6 w-6 rounded-pill bg-fill-strong text-ink-secondary"
              >
                <X size={14} {...ICON} />
              </button>
            )}
          </label>
          <button
            type="button"
            aria-label="Close search"
            onClick={exit}
            className="grid place-items-center h-14 w-14 shrink-0 rounded-pill bg-glass backdrop-blur-glass shadow-float text-ink active:scale-[.98] transition"
          >
            <X size={22} {...ICON} />
          </button>
        </form>
      </div>

      {/* recents panel */}
      <div
        className={cx(
          "app-screen z-40 bg-scrim transition-opacity duration-200",
          recentsOpen ? "opacity-100" : "opacity-0 pointer-events-none"
        )}
        onClick={() => setRecentsOpen(false)}
      />
      <aside
        aria-label="Recent searches"
        aria-hidden={!recentsOpen}
        className={cx(
          "fixed top-0 bottom-edge left-0 z-50 w-[min(86vw,360px)] bg-panel shadow-pop flex flex-col pt-[env(safe-area-inset-top)] transition-transform duration-300 ease-ds",
          recentsOpen ? "translate-x-0" : "-translate-x-full"
        )}
      >
        <div className="h-14 px-4 flex items-center justify-between">
          <p className="text-headline text-ink">Recents</p>
          {recents.length > 0 && (
            <button
              type="button"
              onClick={() => {
                localStorage.removeItem(RECENTS_KEY);
                setRecents([]);
              }}
              className="text-label text-ink-muted hover:text-ink"
            >
              Clear
            </button>
          )}
        </div>
        <div className="flex-1 overflow-y-auto px-2 pb-[calc(16px+env(safe-area-inset-bottom))]">
          {recents.length === 0 ? (
            <p className="px-2 pt-2 text-caption text-ink-muted">Your searches will show up here.</p>
          ) : (
            recents.map((r) => (
              <div key={r} className="flex items-center gap-1 rounded-ds-md hover:bg-fill">
                <button type="button" onClick={() => pickRecent(r)} className="flex-1 min-w-0 h-12 px-2 text-left text-body text-ink truncate">
                  {r}
                </button>
                <IconButton
                  label={`Remove ${r}`}
                  icon={X}
                  variant="plain"
                  size="sm"
                  onClick={() => {
                    const next = recents.filter((x) => x !== r);
                    localStorage.setItem(RECENTS_KEY, JSON.stringify(next));
                    setRecents(next);
                  }}
                />
              </div>
            ))
          )}
        </div>
      </aside>
    </div>
  );
}

export default function SearchPage() {
  return (
    <Suspense>
      <SearchScreen />
    </Suspense>
  );
}
