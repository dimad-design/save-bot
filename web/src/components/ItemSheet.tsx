"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Archive, ArchiveRestore, Check, Copy, ExternalLink, Pencil, Trash2 } from "lucide-react";
import { SHELVES, SHELF_BY_ID, hostOf, relativeDate } from "@/lib/shelves";
import { Button, Chip, ChipRow, Dot, IconButton, Sheet } from "@/components/ui";
import { fetchJson, useLibrary, type Item } from "@/components/library";
import type { GalleryEntryDTO } from "@/lib/search";

function Slide({ entry, title }: { entry: GalleryEntryDTO; title: string }) {
  const ratio = entry.ratio ? Math.min(Math.max(entry.ratio, 0.56), 1.9) : undefined;
  if (!ratio && entry.kind === "image") {
    return (
      <div className="w-full shrink-0 snap-center overflow-hidden rounded-ds-sm bg-fill">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={entry.url ?? entry.thumb_url ?? ""} alt={title} className="block w-full h-auto max-h-[60dvh] object-contain" />
      </div>
    );
  }
  return (
    <div
      className="w-full shrink-0 snap-center overflow-hidden rounded-ds-sm bg-fill grid place-items-center"
      style={ratio ? { aspectRatio: String(ratio) } : { minHeight: 240 }}
    >
      {entry.kind === "video" ? (
        <video
          src={entry.url ?? undefined}
          poster={entry.thumb_url ?? undefined}
          controls
          playsInline
          className="w-full h-full max-h-[60dvh] object-contain"
        />
      ) : (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={entry.url ?? entry.thumb_url ?? ""} alt={title} className="w-full h-full max-h-[60dvh] object-contain" />
      )}
    </div>
  );
}

function Media({ item }: { item: Item }) {
  const [index, setIndex] = useState(0);
  const title = item.title || "";
  const slides: GalleryEntryDTO[] =
    item.gallery && item.gallery.length > 1
      ? item.gallery
      : item.kind === "video" || item.kind === "image"
      ? [{ url: item.media_url, thumb_url: item.thumb_url, kind: item.kind, ratio: item.ratio }]
      : item.thumb_url
      ? [{ url: item.thumb_url, thumb_url: null, kind: "image", ratio: null }]
      : [];
  if (!slides.length) return null;
  return (
    <div className="relative -mx-1 mb-4">
      <div
        className="flex gap-2 overflow-x-auto snap-x snap-mandatory no-scrollbar px-1"
        onScroll={(e) => {
          const el = e.currentTarget;
          setIndex(Math.round(el.scrollLeft / el.clientWidth));
        }}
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
  );
}

export function ItemSheet({ item, onClose }: { item: Item | null; onClose: () => void }) {
  const { emit, toast } = useLibrary();
  const [full, setFull] = useState<Item | null>(null);
  const [editingTags, setEditingTags] = useState(false);
  const [tagsInput, setTagsInput] = useState("");

  useEffect(() => {
    setFull(item);
    setEditingTags(false);
    if (!item) return;
    let cancelled = false;
    if (item.gallery_count > 1 && !item.gallery) {
      fetchJson<{ item: Item }>(`/api/items/${item.id}`)
        .then((d) => !cancelled && setFull((prev) => (prev && prev.id === d.item.id ? { ...prev, gallery: d.item.gallery } : prev)))
        .catch(() => {});
    }
    return () => {
      cancelled = true;
    };
  }, [item?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (item && full && item.id === full.id) setFull((f) => (f ? { ...f, ...item, gallery: f.gallery } : f));
  }, [item]); // eslint-disable-line react-hooks/exhaustive-deps

  const current = full && item && full.id === item.id ? full : item;
  if (!current) return <Sheet open={false} onClose={onClose} label="">{null}</Sheet>;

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
      toast({ message: "Не получилось сохранить" });
      return null;
    }
  };

  const setShelf = async (shelf: string) => {
    if (shelf === current.item_type && !current.needs_review) return;
    const updated = await patch({ item_type: shelf });
    if (updated) toast({ message: `Перенесено в «${SHELF_BY_ID[shelf]?.label ?? shelf}»` });
  };

  const toggleArchive = async () => {
    const archived = !current.archived_at;
    const updated = await patch({ archived });
    if (updated) {
      emit({ type: "removed", id: current.id });
      toast({
        message: archived ? "Перенесено в архив" : "Возвращено из архива",
        actionLabel: "Отменить",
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
    }
  };

  const remove = async () => {
    try {
      await fetchJson(`/api/items/${current.id}`, { method: "DELETE" });
    } catch {
      toast({ message: "Не получилось удалить" });
      return;
    }
    emit({ type: "removed", id: current.id });
    toast({
      message: "Удалено",
      actionLabel: "Отменить",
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
    const updated = await patch({ tags });
    if (updated) setEditingTags(false);
  };

  const copy = (text: string, done: string) =>
    navigator.clipboard
      .writeText(text)
      .then(() => toast({ message: done }))
      .catch(() => toast({ message: "Не получилось скопировать" }));

  const host = hostOf(current.source_url);
  const shelf = SHELF_BY_ID[current.item_type];
  const isPrompt = current.item_type === "prompt";
  const promptText = isPrompt ? current.description || current.summary : null;

  return (
    <Sheet
      open
      onClose={onClose}
      label={current.title || "Запись"}
      footer={
        current.source_url ? (
          <div className="flex gap-2">
            <div className="flex-1 min-w-0">
              <Button variant="primary" size="lg" block href={current.source_url} external icon={ExternalLink}>
                Перейти
              </Button>
            </div>
            <div className="flex-1 min-w-0">
              <Button size="lg" block icon={Copy} onClick={() => copy(current.source_url!, "Ссылка скопирована")}>
                Скопировать ссылку
              </Button>
            </div>
          </div>
        ) : undefined
      }
    >
      <Media item={current} />

      <div className="flex items-center justify-end gap-2 mb-3">
        <IconButton
          label="Изменить темы"
          icon={Pencil}
          variant="outline"
          onClick={() => {
            setTagsInput(current.tags.join(", "));
            setEditingTags(true);
          }}
        />
        <IconButton
          label={current.archived_at ? "Вернуть из архива" : "В архив"}
          icon={current.archived_at ? ArchiveRestore : Archive}
          variant="outline"
          onClick={toggleArchive}
        />
        <IconButton label="Удалить" icon={Trash2} variant="outline" tone="danger" onClick={remove} />
      </div>

      <div className="space-y-1 mb-4">
        <h2 className="text-headline text-ink">{current.title || host || "Без названия"}</h2>
        <p className="text-caption text-ink-muted">
          {[shelf?.label, current.author || host || current.source_platform, relativeDate(current.created_at)]
            .filter(Boolean)
            .join(" · ")}
        </p>
      </div>

      {current.needs_review && (
        <div className="flex items-center gap-3 rounded-ds-lg bg-fill p-3 mb-4">
          <Dot />
          <p className="flex-1 text-caption text-ink-secondary">
            Агент не уверен, что это «{shelf?.label ?? current.item_type}». Выберите полку ниже или подтвердите.
          </p>
          <Button size="sm" variant="secondary" icon={Check} onClick={() => patch({ needs_review: false })}>
            Верно
          </Button>
        </div>
      )}

      {promptText ? (
        <div className="relative rounded-ds-md bg-fill p-4 pr-12 mb-4">
          <p className="text-body text-ink whitespace-pre-wrap">{promptText}</p>
          <div className="absolute top-2 right-2">
            <IconButton
              label="Скопировать промпт"
              icon={Copy}
              variant="plain"
              size="sm"
              onClick={() => copy(promptText, "Промпт скопирован")}
            />
          </div>
        </div>
      ) : (
        (current.summary || current.note) && (
          <p className="text-body text-ink-secondary whitespace-pre-line mb-4">{current.summary || current.note}</p>
        )
      )}

      {editingTags ? (
        <div className="flex gap-2 mb-5">
          <input
            autoFocus
            value={tagsInput}
            onChange={(e) => setTagsInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && saveTags()}
            placeholder="motion, ios, иконки"
            aria-label="Темы"
            className="flex-1 min-w-0 h-control-md px-3.5 rounded-ds-md bg-fill text-body text-ink placeholder:text-ink-muted outline-none focus:bg-panel focus:shadow-[inset_0_0_0_1px_var(--line-control)]"
          />
          <Button variant="primary" onClick={saveTags}>
            Сохранить
          </Button>
        </div>
      ) : (
        current.tags.length > 0 && (
          <div className="flex flex-wrap gap-x-3 gap-y-1 mb-5">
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

      <p className="text-caption text-ink-muted mb-2">Полка</p>
      <div className="mb-5">
        <ChipRow wrap>
          {SHELVES.map((s) => (
            <Chip key={s.id} pressed={s.id === current.item_type} onClick={() => setShelf(s.id)}>
              {s.label}
            </Chip>
          ))}
        </ChipRow>
      </div>

    </Sheet>
  );
}

