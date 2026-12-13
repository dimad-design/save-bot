import {
  BookOpen,
  Blocks,
  Box,
  FolderGit2,
  Image as ImageIcon,
  Link2,
  MessageSquareText,
  type LucideIcon,
} from "lucide-react";

export interface ShelfDef {
  id: string;
  label: string;
  forms: [string, string, string];
  icon: LucideIcon;
}

export const SHELVES: ShelfDef[] = [
  { id: "media", label: "Медиа", forms: ["медиа", "медиа", "медиа"], icon: ImageIcon },
  { id: "repo", label: "Репо", forms: ["репо", "репо", "репо"], icon: FolderGit2 },
  { id: "skill", label: "Скиллы", forms: ["скилл", "скилла", "скиллов"], icon: Blocks },
  { id: "prompt", label: "Промпты", forms: ["промпт", "промпта", "промптов"], icon: MessageSquareText },
  { id: "component", label: "Компоненты", forms: ["компонент", "компонента", "компонентов"], icon: Box },
  { id: "resource", label: "Ресурсы", forms: ["ресурс", "ресурса", "ресурсов"], icon: Link2 },
  { id: "read", label: "Читать", forms: ["статья", "статьи", "статей"], icon: BookOpen },
];

export const SHELF_BY_ID: Record<string, ShelfDef> = Object.fromEntries(
  SHELVES.map((s) => [s.id, s])
);

export function plural(n: number, forms: [string, string, string]): string {
  const mod10 = n % 10;
  const mod100 = n % 100;
  if (mod10 === 1 && mod100 !== 11) return forms[0];
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return forms[1];
  return forms[2];
}

export function countLabel(n: number): string {
  return `${n} ${plural(n, ["элемент", "элемента", "элементов"])}`;
}

export function formatCounts(counts: Record<string, number>): string {
  return SHELVES.filter((s) => counts[s.id])
    .map((s) => `${counts[s.id]} ${plural(counts[s.id], s.forms)}`)
    .join(" · ");
}

export function hostOf(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return null;
  }
}

export function relativeDate(iso: string): string {
  const d = new Date(iso);
  const now = new Date();
  const startOf = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const days = Math.round((startOf(now) - startOf(d)) / 86400000);
  if (days === 0) return "Сегодня";
  if (days === 1) return "Вчера";
  if (days < 7) return `${days} ${plural(days, ["день", "дня", "дней"])} назад`;
  return d.toLocaleDateString("ru-RU", {
    day: "numeric",
    month: "long",
    ...(d.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}),
  });
}
