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
  { id: "media", label: "Media", forms: ["media item", "media items", "media items"], icon: ImageIcon },
  { id: "repo", label: "Repos", forms: ["repo", "repos", "repos"], icon: FolderGit2 },
  { id: "skill", label: "Skills", forms: ["skill", "skills", "skills"], icon: Blocks },
  { id: "prompt", label: "Prompts", forms: ["prompt", "prompts", "prompts"], icon: MessageSquareText },
  { id: "component", label: "Components", forms: ["component", "components", "components"], icon: Box },
  { id: "resource", label: "Resources", forms: ["resource", "resources", "resources"], icon: Link2 },
  { id: "read", label: "Read", forms: ["article", "articles", "articles"], icon: BookOpen },
];

export const SHELF_BY_ID: Record<string, ShelfDef> = Object.fromEntries(
  SHELVES.map((s) => [s.id, s])
);

export function plural(n: number, forms: [string, string, string]): string {
  return n === 1 ? forms[0] : forms[1];
}

export function countLabel(n: number): string {
  return `${n} ${plural(n, ["item", "items", "items"])}`;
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
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days < 7) return `${days} days ago`;
  return d.toLocaleDateString("en-US", {
    day: "numeric",
    month: "short",
    ...(d.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}),
  });
}
