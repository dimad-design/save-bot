"use client";

import Link from "next/link";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  Archive,
  ArchiveRestore,
  ArrowUpRight,
  Check,
  ChevronLeft,
  Copy,
  ExternalLink,
  FolderInput,
  Link2,
  MoreHorizontal,
  Pencil,
  Share,
  Trash2,
} from "lucide-react";
import { SHELVES, SHELF_BY_ID, hostOf, relativeDate } from "@/lib/shelves";
import { ActionList, Button, Chip, ChipRow, Dot, ICON, IconButton, Sheet, type ActionItem } from "@/components/ui";
import { fetchJson, useLibrary, type Item } from "@/components/library";
import type { GalleryEntryDTO } from "@/lib/search";

const EASE = "cubic-bezier(.2,.8,.2,1)";
const reduceMotion = () =>
  typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Rect of the tile the item was opened from, if it is still on screen. */
function tileRect(id: string): DOMRect | null {
  const el = document.querySelector<HTMLElement>(`[data-tile="${CSS.escape(id)}"]`);
  if (!el) return null;
  const r = el.getBoundingClientRect();
  if (r.bottom < 0 || r.top > window.innerHeight || r.width === 0) return null;
  return r;
}

/** Transform that puts `to` (the hero in place) onto `from` (the tile). */
function flip(from: DOMRect, to: DOMRect) {
  const s = from.width / to.width;
  const dx = from.left - to.left;
  const dy = from.top + from.height / 2 - (to.top + (to.height * s) / 2);
  return `translate(${dx}px, ${dy}px) scale(${s})`;
}

function Slide({ entry, title }: { entry: GalleryEntryDTO; title: string }) {
  const src = entry.url ?? entry.thumb_url ?? "";
  return (
    <div className="w-full shrink-0 snap-center grid place-items-center">
      {entry.kind === "video" ? (
        <video
          src={entry.url ?? undefined}
          poster={entry.thumb_url ?? undefined}
          controls
          playsInline
          autoPlay
          muted
          loop
          className="block w-full h-auto max-h-[68dvh] object-contain"
        />
      ) : (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt={title} className="block w-full h-auto max-h-[68dvh] object-contain" />
      )}
    </div>
  );
}

function slidesOf(item: Item): GalleryEntryDTO[] {
  if (item.gallery && item.gallery.length > 1) return item.gallery;
  if (item.kind === "video" || item.kind === "image")
    return [{ url: item.media_url, thumb_url: item.thumb_url, kind: item.kind, ratio: item.ratio }];
  if (item.thumb_url) return [{ url: item.thumb_url, thumb_url: null, kind: "image", ratio: null }];
  return [];
}

export function ItemView({
  item,
  onRequestClose,
  onClosed,
}: {
  item: Item;
  /** Asks to close (goes back in history); the view animates out on popstate. */
  onRequestClose: () => void;
  /** Called after the closing animation, to unmount. */
  onClosed: () => void;
}) {
  const onClose = onClosed;
  const { emit, toast } = useLibrary();
  const [current, setCurrent] = useState<Item>(item);
  const [index, setIndex] = useState(0);
  const [menu, setMenu] = useState(false);
  const [shelfPicker, setShelfPicker] = useState(false);
  const [editingTags, setEditingTags] = useState(false);
  const [tagsInput, setTagsInput] = useState("");
  const rootRef = useRef<HTMLDivElement>(null);
  const heroRef = useRef<HTMLDivElement>(null);
  const restRef = useRef<HTMLDivElement>(null);
  const closing = useRef(false);

  // Keep in sync with edits; load the gallery once.
  useEffect(() => setCurrent((c) => ({ ...c, ...item, gallery: c.gallery ?? item.gallery })), [item]);
  useEffect(() => {
    if (item.gallery_count > 1 && !item.gallery) {
      fetchJson<{ item: Item }>(`/api/items/${item.id}`)
        .then((d) => setCurrent((c) => ({ ...c, gallery: d.item.gallery })))
        .catch(() => {});
    }
  }, [item.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // Open: the picture grows out of its tile.
  useLayoutEffect(() => {
    const root = rootRef.current;
    const hero = heroRef.current;
    const from = tileRect(item.id);
    if (!root) return;
    if (reduceMotion()) return;
    root.animate([{ backgroundColor: "transparent" }, { backgroundColor: "var(--bg)" }], {
      duration: 260,
      easing: EASE,
    });
    restRef.current?.animate([{ opacity: 0, transform: "translateY(12px)" }, { opacity: 1, transform: "none" }], {
      duration: 260,
      delay: 90,
      easing: EASE,
      fill: "backwards",
    });
    if (hero && from) {
      hero.animate([{ transform: flip(from, hero.getBoundingClientRect()), borderRadius: "6px" }, { transform: "none" }], {
        duration: 320,
        easing: EASE,
      });
    } else if (hero) {
      hero.animate([{ opacity: 0, transform: "scale(.96)" }, { opacity: 1, transform: "none" }], {
        duration: 220,
        easing: EASE,
      });
    }
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Close: shrink back into the tile, then unmount.
  const close = useCallback(() => {
    if (closing.current) return;
    closing.current = true;
    const root = rootRef.current;
    const hero = heroRef.current;
    const to = tileRect(item.id);
    if (!root || reduceMotion()) return onClose();
    const anims: Animation[] = [
      root.animate([{ backgroundColor: "var(--bg)" }, { backgroundColor: "transparent" }], {
        duration: 260,
        easing: EASE,
        fill: "forwards",
      }),
    ];
    if (restRef.current)
      anims.push(restRef.current.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 140, fill: "forwards" }));
    root.querySelectorAll<HTMLElement>("[data-chrome]").forEach((el) =>
      anims.push(el.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 140, fill: "forwards" }))
    );
    if (hero) {
      anims.push(
        hero.animate(
          to
            ? [{ transform: "none" }, { transform: flip(to, hero.getBoundingClientRect()), borderRadius: "6px" }]
            : [{ opacity: 1 }, { opacity: 0, transform: "scale(.96)" }],
          { duration: to ? 300 : 180, easing: EASE, fill: "forwards" }
        )
      );
    }
    Promise.all(anims.map((a) => a.finished)).finally(onClose);
  }, [item.id, onClose]);

  useEffect(() => {
    window.addEventListener("popstate", close);
    return () => window.removeEventListener("popstate", close);
  }, [close]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && !menu && !shelfPicker && onRequestClose();
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = prev;
      window.removeEventListener("keydown", onKey);
    };
  }, [onRequestClose, menu, shelfPicker]);

  const patch = async (body: Record<string, unknown>) => {
    try {
      const d = await fetchJson<{ item: Item }>(`/api/items/${current.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      emit({ type: "updated", item: d.item });
      return d.item;
    } catch {
      toast({ message: "Couldn’t save. Try again." });
      return null;
    }
  };

  const setShelf = async (shelf: string) => {
    setShelfPicker(false);
    if (shelf === current.item_type && !current.needs_review) return;
    const updated = await patch({ item_type: shelf });
    if (updated) toast({ message: `Moved to ${SHELF_BY_ID[shelf]?.label ?? shelf}` });
  };

  const toggleArchive = async () => {
    setMenu(false);
    const archived = !current.archived_at;
    const updated = await patch({ archived });
    if (!updated) return;
    emit({ type: "removed", id: current.id });
    toast({
      message: archived ? "Moved to archive" : "Restored from archive",
      actionLabel: "Undo",
      ms: 8000,
      onAction: async () => {
        const back = await fetchJson<{ item: Item }>(`/api/items/${current.id}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ archived: !archived }),
        }).catch(() => null);
        if (back) emit({ type: "restored", item: back.item });
      },
    });
  };

  const remove = async () => {
    setMenu(false);
    try {
      await fetchJson(`/api/items/${current.id}`, { method: "DELETE" });
    } catch {
      toast({ message: "Couldn’t delete. Try again." });
      return;
    }
    emit({ type: "removed", id: current.id });
    toast({
      message: "Item deleted",
      actionLabel: "Undo",
      ms: 9000,
      onAction: async () => {
        const back = await fetchJson<{ item: Item }>(`/api/items/${current.id}/restore`, { method: "POST" }).catch(
          () => null
        );
        if (back) emit({ type: "restored", item: back.item });
      },
    });
  };

  const saveTags = async () => {
    const tags = tagsInput
      .split(/[,\s]+/)
      .map((t) => t.trim())
      .filter(Boolean);
    if (await patch({ tags })) setEditingTags(false);
  };

  const copy = (text: string, done: string) =>
    navigator.clipboard
      .writeText(text)
      .then(() => toast({ message: done }))
      .catch(() => toast({ message: "Couldn’t copy. Try again." }));

  const share = async () => {
    if (!current.source_url) return;
    if (navigator.share) {
      await navigator.share({ title: current.title || undefined, url: current.source_url }).catch(() => {});
    } else copy(current.source_url, "Link copied");
  };

  const host = hostOf(current.source_url);
  const shelf = SHELF_BY_ID[current.item_type];
  const isPrompt = current.item_type === "prompt";
  const promptText = isPrompt ? current.description || current.summary : null;
  const slides = slidesOf(current);
  const title = current.title || host || "Untitled";

  const actions: ActionItem[][] = [
    [
      ...(current.source_url
        ? [
            { label: "Copy link", icon: Link2, onClick: () => (setMenu(false), copy(current.source_url!, "Link copied")) },
            { label: "Share", icon: Share, onClick: () => (setMenu(false), share()) },
          ]
        : []),
      {
        label: "Edit topics",
        icon: Pencil,
        onClick: () => {
          setMenu(false);
          setTagsInput(current.tags.join(", "));
          setEditingTags(true);
        },
      },
      { label: "Move to another shelf", icon: FolderInput, onClick: () => (setMenu(false), setShelfPicker(true)) },
    ],
    [
      current.archived_at
        ? { label: "Restore from archive", icon: ArchiveRestore, onClick: toggleArchive }
        : { label: "Archive", icon: Archive, onClick: toggleArchive },
    ],
    [{ label: "Delete", icon: Trash2, onClick: remove, tone: "danger" }],
  ];

  return (
    <div
      ref={rootRef}
      role="dialog"
      aria-modal="true"
      aria-label={title}
      className="app-screen z-[35] bg-bg overflow-y-auto overscroll-contain"
    >
      {/* top bar */}
      <div
        data-chrome
        className="sticky top-0 z-10 flex items-center justify-between px-3 pt-[var(--top)] pb-2 pointer-events-none"
      >
        <span className="pointer-events-auto">
          <IconButton label="Back" icon={ChevronLeft} variant="glass" onClick={onRequestClose} />
        </span>
        {current.source_url && (
          <a
            href={current.source_url}
            target="_blank"
            rel="noopener noreferrer"
            aria-label="Open original"
            className="pointer-events-auto grid place-items-center h-10 w-10 rounded-pill text-ink-secondary hover:text-ink"
          >
            <ArrowUpRight size={20} {...ICON} />
          </a>
        )}
      </div>

      {/* hero */}
      {slides.length > 0 && (
        <div ref={heroRef} className="relative origin-top-left will-change-transform -mt-2">
          <div
            className="flex overflow-x-auto snap-x snap-mandatory no-scrollbar"
            onScroll={(e) => setIndex(Math.round(e.currentTarget.scrollLeft / e.currentTarget.clientWidth))}
          >
            {slides.map((s, i) => (
              <Slide key={i} entry={s} title={title} />
            ))}
          </div>
          {slides.length > 1 && (
            <span className="absolute top-3 right-4 h-6 px-2 inline-flex items-center rounded-pill bg-media-overlay text-media-on text-micro backdrop-blur-sm">
              {index + 1} / {slides.length}
            </span>
          )}
        </div>
      )}

      {/* details */}
      <div ref={restRef} className="mx-auto max-w-[680px] px-4 pt-5 pb-nav">
        <h2 className="text-headline text-ink">{title}</h2>
        <p className="mt-1 text-caption text-ink-muted">
          {[shelf?.label, current.author || host || current.source_platform, relativeDate(current.created_at)]
            .filter(Boolean)
            .join(" · ")}
        </p>

        {current.needs_review && (
          <div className="mt-4 rounded-ds-lg bg-fill p-3 space-y-3">
            <p className="flex items-start gap-2 text-caption text-ink-secondary">
              <span className="mt-1.5">
                <Dot />
              </span>
              The bot wasn’t sure this belongs in {shelf?.label ?? current.item_type}.
            </p>
            <div className="flex gap-2">
              <Button size="sm" icon={Check} onClick={() => patch({ needs_review: false })}>
                Keep in {shelf?.label ?? "this shelf"}
              </Button>
              <Button size="sm" variant="soft" icon={FolderInput} onClick={() => setShelfPicker(true)}>
                Move
              </Button>
            </div>
          </div>
        )}

        {promptText ? (
          <div className="relative mt-4 rounded-ds-md bg-fill p-4 pr-12">
            <p className="text-body text-ink whitespace-pre-wrap">{promptText}</p>
            <div className="absolute top-2 right-2">
              <IconButton label="Copy prompt" icon={Copy} variant="plain" size="sm" onClick={() => copy(promptText, "Prompt copied")} />
            </div>
          </div>
        ) : (
          (current.summary || current.note) && (
            <p className="mt-4 text-body text-ink-secondary whitespace-pre-line">{current.summary || current.note}</p>
          )
        )}

        {editingTags ? (
          <div className="flex gap-2 mt-4">
            <input
              autoFocus
              value={tagsInput}
              onChange={(e) => setTagsInput(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && saveTags()}
              placeholder="motion, ios, icons"
              aria-label="Topics"
              className="flex-1 min-w-0 h-control-md px-3.5 rounded-ds-md bg-fill text-body text-ink placeholder:text-ink-muted outline-none focus:bg-panel focus:shadow-[inset_0_0_0_1px_var(--line-control)]"
            />
            <Button variant="primary" onClick={saveTags}>
              Save topics
            </Button>
          </div>
        ) : (
          current.tags.length > 0 && (
            <div className="flex flex-wrap gap-x-3 gap-y-1 mt-4">
              {current.tags.map((t) => (
                <Link
                  key={t}
                  href={`/search?tag=${encodeURIComponent(t)}`}
                  onClick={onClose}
                  className="text-caption text-ink-muted hover:text-ink"
                >
                  #{t}
                </Link>
              ))}
            </div>
          )
        )}
      </div>

      {/* bottom bar */}
      <div
        data-chrome
        className="fixed inset-x-0 bottom-edge z-10 flex items-center justify-center gap-3 px-4 pt-6 pb-edge bg-gradient-to-t from-bg via-bg/80 to-transparent"
      >
        {current.source_url && <IconButton label="Share" icon={Share} variant="glass" onClick={share} />}
        {current.source_url ? (
          <a
            href={current.source_url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center justify-center gap-2 h-12 min-w-[148px] px-7 rounded-pill bg-primary text-primary-on text-label font-semibold shadow-float transition active:scale-[.98]"
          >
            <ExternalLink size={18} {...ICON} />
            Open original
          </a>
        ) : null}
        <IconButton label="More actions" icon={MoreHorizontal} variant="glass" onClick={() => setMenu(true)} />
      </div>

      <Sheet open={menu} onClose={() => setMenu(false)} label="Actions">
        <ActionList groups={actions.filter((g) => g.length)} />
      </Sheet>

      <Sheet open={shelfPicker} onClose={() => setShelfPicker(false)} label="Move to shelf">
        <p className="text-headline text-ink mb-3">Move to shelf</p>
        <ChipRow wrap>
          {SHELVES.map((s) => (
            <Chip key={s.id} pressed={s.id === current.item_type} onClick={() => setShelf(s.id)}>
              {s.label}
            </Chip>
          ))}
        </ChipRow>
      </Sheet>
    </div>
  );
}
