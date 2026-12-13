"use client";

import { Layers, Link2, Play } from "lucide-react";
import { SHELF_BY_ID, hostOf } from "@/lib/shelves";
import { cx, Dot, ICON, Skeleton } from "@/components/ui";
import { useLibrary, type Item } from "@/components/library";

function clampRatio(r: number | null): number {
  if (!r) return 1;
  return Math.min(Math.max(r, 0.56), 1.9);
}

function Overlay({ item }: { item: Item }) {
  return (
    <>
      {item.needs_review && (
        <span className="absolute top-2 left-2 grid place-items-center h-5 w-5 rounded-pill bg-media-overlay backdrop-blur-sm">
          <Dot />
        </span>
      )}
      {(item.kind === "video" || item.gallery_count > 1) && (
        <span className="absolute top-2 right-2 inline-flex items-center gap-1 h-6 min-w-6 px-1.5 justify-center rounded-pill bg-media-overlay text-media-on text-micro backdrop-blur-sm">
          {item.gallery_count > 1 ? (
            <>
              <Layers size={12} {...ICON} />
              {item.gallery_count}
            </>
          ) : (
            <Play size={12} {...ICON} fill="currentColor" />
          )}
        </span>
      )}
    </>
  );
}

/**
 * One saved item as a tile. Slots by content:
 * media → image/video tile only; page with preview → image + title + host;
 * page without preview (prompts, articles) → text card.
 */
export function ItemCard({ item, showMeta }: { item: Item; showMeta?: boolean }) {
  const { openItem } = useLibrary();
  const host = hostOf(item.source_url);
  const isMediaFile = item.kind === "video" || item.kind === "image";
  const preview = item.thumb_url || (item.kind === "image" ? item.media_url : null);
  const withTitle = showMeta || item.item_type !== "media";
  const title = item.title || host || "Untitled";

  if (!preview && !isMediaFile) {
    const isPrompt = item.item_type === "prompt";
    return (
      <button
        type="button"
        onClick={() => openItem(item)}
        data-tile={item.id}
        className="relative w-full text-left rounded-ds-sm bg-panel shadow-[inset_0_0_0_1px_var(--line)] p-4 space-y-2 hover:bg-fill transition-colors duration-150"
      >
        {item.needs_review && (
          <span className="absolute top-3 right-3">
            <Dot />
          </span>
        )}
        <p className="text-headline text-ink line-clamp-3 pr-3">{title}</p>
        {(isPrompt ? item.description || item.summary : item.summary) && (
          <p className={cx("text-caption text-ink-secondary whitespace-pre-line", isPrompt ? "line-clamp-6" : "line-clamp-3")}>
            {isPrompt ? item.description || item.summary : item.summary}
          </p>
        )}
        {host && (
          <p className="flex items-center gap-1 text-caption text-ink-muted">
            <Link2 size={14} {...ICON} />
            <span className="truncate">{host}</span>
          </p>
        )}
      </button>
    );
  }

  return (
    <button type="button" onClick={() => openItem(item)} className="group block w-full text-left">
      <div
        data-tile={item.id}
        className="relative w-full overflow-hidden rounded-ds-xs bg-fill"
        style={isMediaFile ? { aspectRatio: String(clampRatio(item.ratio)) } : undefined}
      >
        {preview ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={preview}
            alt={item.title || ""}
            loading="lazy"
            className={cx(
              "block w-full transition-transform duration-300 ease-ds group-hover:scale-[1.02]",
              isMediaFile ? "h-full object-cover" : "h-auto min-h-24"
            )}
          />
        ) : (
          <video
            src={item.media_url ?? undefined}
            muted
            playsInline
            preload="metadata"
            className="block w-full h-full object-cover"
          />
        )}
        <Overlay item={item} />
      </div>
      {withTitle && (
        <div className="pt-2 pb-1 space-y-0.5">
          <p className="text-[15px] leading-5 font-medium text-ink line-clamp-2">{title}</p>
          <p className="text-caption text-ink-muted truncate">
            {showMeta && item.item_type !== "media" ? `${SHELF_BY_ID[item.item_type]?.label ?? item.item_type} · ` : ""}
            {host || item.source_platform}
          </p>
        </div>
      )}
    </button>
  );
}

export function MasonryGrid({ children }: { children: React.ReactNode }) {
  return (
    <div className="columns-2 gap-2 sm:columns-3 min-[960px]:columns-4 min-[960px]:gap-4 xl:columns-5 [&>*]:break-inside-avoid [&>*]:mb-2 min-[960px]:[&>*]:mb-4">
      {children}
    </div>
  );
}

const SKELETON_RATIOS = [0.8, 1.2, 1, 0.7, 1.35, 0.9, 1.1, 0.75, 1.25, 1];

export function GridSkeleton({ count = 10 }: { count?: number }) {
  return (
    <MasonryGrid>
      {SKELETON_RATIOS.slice(0, count).map((r, i) => (
        <Skeleton key={i} className="w-full rounded-ds-xs" style={{ aspectRatio: String(r) }} />
      ))}
    </MasonryGrid>
  );
}
