"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import { Home, Inbox, Search, X, type LucideIcon } from "lucide-react";

export const ICON = { strokeWidth: 1.75 } as const;

function cx(...parts: (string | false | null | undefined)[]) {
  return parts.filter(Boolean).join(" ");
}
export { cx };

const press = "transition duration-150 ease-ds active:scale-[.98]";

/* ---------- IconButton ---------- */

type IconButtonVariant = "fill" | "plain" | "glass" | "outline";

export function IconButton({
  label,
  icon: Icon,
  variant = "fill",
  size = "md",
  href,
  onClick,
  badge,
  tone,
  className,
}: {
  label: string;
  icon: LucideIcon;
  tone?: "danger";
  variant?: IconButtonVariant;
  size?: "sm" | "md";
  href?: string;
  onClick?: () => void;
  badge?: boolean;
  className?: string;
}) {
  const cls = cx(
    "relative inline-grid place-items-center rounded-pill shrink-0",
    press,
    size === "sm" ? "h-8 w-8" : "h-10 w-10",
    variant === "fill" && "bg-fill text-ink hover:bg-fill-strong",
    variant === "plain" && "text-ink-muted hover:text-ink hover:bg-fill",
    variant === "glass" && "bg-glass backdrop-blur-glass shadow-float text-ink",
    variant === "outline" && "bg-panel text-ink shadow-[inset_0_0_0_1px_var(--line)] hover:bg-fill",
    tone === "danger" && "!text-danger",
    className
  );
  const inner = (
    <>
      <Icon size={size === "sm" ? 16 : 20} {...ICON} />
      {badge && <span className="absolute top-1.5 right-1.5 h-2 w-2 rounded-pill bg-signal" />}
    </>
  );
  if (href) {
    return (
      <Link href={href} aria-label={label} title={label} className={cls}>
        {inner}
      </Link>
    );
  }
  return (
    <button type="button" aria-label={label} title={label} onClick={onClick} className={cls}>
      {inner}
    </button>
  );
}

/* ---------- Button ---------- */

export function Button({
  children,
  variant = "secondary",
  size = "md",
  block,
  href,
  external,
  onClick,
  disabled,
  icon: Icon,
}: {
  children: ReactNode;
  variant?: "primary" | "secondary" | "soft" | "danger";
  size?: "sm" | "md" | "lg";
  block?: boolean;
  href?: string;
  external?: boolean;
  onClick?: () => void;
  disabled?: boolean;
  icon?: LucideIcon;
}) {
  const cls = cx(
    "inline-flex items-center justify-center gap-2 rounded-pill text-label whitespace-nowrap",
    press,
    size === "sm" && "h-control-sm px-3",
    size === "md" && "h-control-md px-4",
    size === "lg" && "h-control-lg px-6 text-[15px]",
    block && "w-full",
    disabled
      ? "bg-fill text-ink-disabled pointer-events-none"
      : cx(
          variant === "primary" && "bg-primary text-primary-on hover:bg-primary-hover",
          variant === "secondary" && "bg-panel text-ink shadow-[inset_0_0_0_1px_var(--line-strong)] hover:bg-fill",
          variant === "soft" && "bg-fill text-ink hover:bg-fill-strong",
          variant === "danger" && "bg-danger-soft text-danger"
        )
  );
  const inner = (
    <>
      {Icon && <Icon size={size === "sm" ? 16 : 18} {...ICON} />}
      {children}
    </>
  );
  if (href) {
    return (
      <a
        href={href}
        className={cls}
        {...(external ? { target: "_blank", rel: "noopener noreferrer" } : {})}
      >
        {inner}
      </a>
    );
  }
  return (
    <button type="button" className={cls} onClick={onClick} disabled={disabled}>
      {inner}
    </button>
  );
}

/* ---------- Chip ---------- */

export function Chip({
  children,
  pressed,
  count,
  onClick,
  href,
}: {
  children: ReactNode;
  pressed?: boolean;
  count?: number;
  onClick?: () => void;
  href?: string;
}) {
  const cls = cx(
    "inline-flex items-center gap-1.5 h-control-sm px-3 rounded-pill text-label whitespace-nowrap shrink-0 transition-colors duration-150",
    pressed ? "bg-primary text-primary-on" : "bg-fill text-ink hover:bg-fill-strong"
  );
  const inner = (
    <>
      {children}
      {count !== undefined && (
        <span className={cx("font-normal", pressed ? "opacity-70" : "text-ink-muted")}>{count}</span>
      )}
    </>
  );
  if (href) {
    return (
      <Link href={href} className={cls}>
        {inner}
      </Link>
    );
  }
  return (
    <button type="button" aria-pressed={!!pressed} onClick={onClick} className={cls}>
      {inner}
    </button>
  );
}

export function ChipRow({ children, wrap }: { children: ReactNode; wrap?: boolean }) {
  return (
    <div
      className={cx(
        "flex gap-2",
        wrap ? "flex-wrap" : "overflow-x-auto no-scrollbar -mx-4 px-4 md:-mx-8 md:px-8"
      )}
    >
      {children}
    </div>
  );
}

/* ---------- SearchField ---------- */

export function SearchField({
  value,
  onChange,
  placeholder = "Try “loading animation”",
  autoFocus,
}: {
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  autoFocus?: boolean;
}) {
  return (
    <label className="flex-1 min-w-0 flex items-center gap-2 h-control-md px-3.5 rounded-pill bg-fill text-ink-muted transition-colors duration-150 focus-within:bg-panel focus-within:shadow-[inset_0_0_0_1px_var(--line-control)]">
      <Search size={18} {...ICON} className="shrink-0" />
      <input
        type="search"
        value={value}
        autoFocus={autoFocus}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        aria-label="Search"
        className="flex-1 min-w-0 bg-transparent text-body text-ink placeholder:text-ink-muted outline-none [&::-webkit-search-cancel-button]:hidden"
        style={{ outline: "none" }}
      />
      {value && (
        <button
          type="button"
          aria-label="Clear"
          onClick={() => onChange("")}
          className="grid place-items-center h-6 w-6 rounded-pill bg-fill-strong text-ink-secondary"
        >
          <X size={14} {...ICON} />
        </button>
      )}
    </label>
  );
}

export function SearchLink() {
  return (
    <Link
      href="/search"
      className="flex-1 min-w-0 flex items-center gap-2 h-control-md px-3.5 rounded-pill bg-fill text-ink-muted hover:bg-fill-strong transition-colors duration-150"
    >
      <Search size={18} {...ICON} className="shrink-0" />
      <span className="truncate text-body">Try “loading animation”</span>
    </Link>
  );
}

/* ---------- TopBar / Page ---------- */

export function TopBar({ children }: { children: ReactNode }) {
  return (
    <header className="sticky top-0 z-20 pt-[var(--top)] pb-2 bg-gradient-to-b from-bg from-70% to-transparent">
      <div className="max-w-page mx-auto h-14 px-4 md:px-8 flex items-center gap-2">{children}</div>
    </header>
  );
}

export function Page({ children }: { children: ReactNode }) {
  return <main className="max-w-page mx-auto px-4 md:px-8 pt-2 pb-nav">{children}</main>;
}

export function PageHeader({ title, meta }: { title: string; meta?: string }) {
  return (
    <div className="text-center pt-4 pb-6 space-y-1">
      <h1 className="text-display text-ink">{title}</h1>
      {meta && <p className="text-caption text-ink-muted">{meta}</p>}
    </div>
  );
}

export function SectionLabel({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-2 mt-8 mb-3">
      <h2 className="text-headline text-ink">{children}</h2>
      {action}
    </div>
  );
}

/* ---------- BottomNav ---------- */

const NAV = [
  { href: "/", label: "Home", icon: Home },
  { href: "/new", label: "New", icon: Inbox },
];

/** Glass capsule with the sections, and search as its own round button. */
export function BottomNav() {
  const pathname = usePathname();
  if (pathname.startsWith("/search")) return null;
  return (
    <div className="fixed inset-x-0 bottom-nav z-30 flex justify-center gap-2 pointer-events-none">
      <nav
        aria-label="Sections"
        className="pointer-events-auto inline-flex gap-1 p-1.5 rounded-pill bg-glass backdrop-blur-glass shadow-float"
      >
        {NAV.map(({ href, label, icon: Icon }) => {
          const active = href === "/" ? pathname === "/" || pathname.startsWith("/shelf") : pathname.startsWith(href);
          return (
            <Link
              key={href}
              href={href}
              aria-label={label}
              title={label}
              aria-current={active ? "page" : undefined}
              className={cx(
                "grid place-items-center h-11 w-11 rounded-pill transition-colors duration-150",
                active ? "bg-fill text-ink" : "text-ink-muted hover:text-ink"
              )}
            >
              <Icon size={22} {...ICON} />
            </Link>
          );
        })}
      </nav>
      <Link
        href="/search"
        aria-label="Search"
        title="Search"
        className={cx(
          "pointer-events-auto grid place-items-center h-14 w-14 rounded-pill bg-glass backdrop-blur-glass shadow-float text-ink",
          press
        )}
      >
        <Search size={22} {...ICON} />
      </Link>
    </div>
  );
}

/* ---------- scroll lock ---------- */

let scrollLocks = 0;

/**
 * Holds the page still while an overlay is up. Overlays stack (a sheet over the
 * item view), so they share one count; each saving and restoring `overflow` by
 * itself can leave the page locked after everything is closed.
 */
export function useScrollLock(locked: boolean) {
  useEffect(() => {
    if (!locked) return;
    scrollLocks++;
    document.body.style.overflow = "hidden";
    return () => {
      if (--scrollLocks === 0) document.body.style.overflow = "";
    };
  }, [locked]);
}

/* ---------- Sheet ---------- */

export function Sheet({
  open,
  onClose,
  children,
  footer,
  label,
}: {
  open: boolean;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  label: string;
}) {
  useScrollLock(open);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div
      className="app-screen z-40 bg-scrim flex items-end sm:items-center justify-center sm:p-6 animate-fade"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={label}
        onClick={(e) => e.stopPropagation()}
        className="w-full sm:max-w-[520px] max-h-[92dvh] flex flex-col bg-panel rounded-t-ds-2xl sm:rounded-ds-2xl shadow-pop animate-rise"
      >
        <div className="sm:hidden mx-auto mt-2 mb-1 h-1 w-9 rounded-pill bg-fill-strong shrink-0" />
        <div className="overflow-y-auto px-4 sm:px-6 pt-2 sm:pt-6 pb-4">{children}</div>
        {footer && (
          <div className="px-4 sm:px-6 pt-2 pb-[calc(16px+env(safe-area-inset-bottom))] sm:pb-6 shrink-0">
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}

/* ---------- ActionList ---------- */

export interface ActionItem {
  label: string;
  icon: LucideIcon;
  onClick?: () => void;
  href?: string;
  tone?: "danger";
}

export function ActionList({ groups }: { groups: ActionItem[][] }) {
  return (
    <div className="space-y-2">
      {groups.map((group, gi) => (
        <div key={gi} className="rounded-ds-lg bg-fill overflow-hidden divide-y divide-line">
          {group.map((a) => {
            const cls = cx(
              "w-full h-12 px-4 flex items-center justify-between gap-3 text-body text-left hover:bg-fill-strong transition-colors duration-150",
              a.tone === "danger" ? "text-danger" : "text-ink"
            );
            const inner = (
              <>
                <span>{a.label}</span>
                <a.icon size={20} {...ICON} />
              </>
            );
            return a.href ? (
              <a key={a.label} href={a.href} target="_blank" rel="noopener noreferrer" className={cls}>
                {inner}
              </a>
            ) : (
              <button key={a.label} type="button" onClick={a.onClick} className={cls}>
                {inner}
              </button>
            );
          })}
        </div>
      ))}
    </div>
  );
}

/* ---------- Toast ---------- */

export function Toast({
  message,
  actionLabel,
  onAction,
  onClose,
}: {
  message: string;
  actionLabel?: string;
  onAction?: () => void;
  onClose: () => void;
}) {
  return (
    <div
      role="status"
      className="fixed left-1/2 -translate-x-1/2 bottom-toast z-50 inline-flex items-center gap-3 min-h-12 max-w-[min(440px,calc(100vw-24px))] py-1.5 pr-1.5 pl-4 rounded-pill bg-primary text-primary-on shadow-pop text-label animate-rise"
    >
      <span className="flex-1 min-w-0 truncate font-normal">{message}</span>
      {actionLabel && onAction && (
        <button
          type="button"
          onClick={onAction}
          className="h-9 px-3 rounded-pill bg-primary-hover text-[13px] font-semibold shrink-0"
        >
          {actionLabel}
        </button>
      )}
      <button
        type="button"
        aria-label="Dismiss"
        onClick={onClose}
        className="grid place-items-center h-9 w-9 rounded-pill opacity-70 shrink-0"
      >
        <X size={16} {...ICON} />
      </button>
    </div>
  );
}

/* ---------- EmptyState / Skeleton / Badge ---------- */

export function EmptyState({
  icon: Icon,
  title,
  text,
  action,
}: {
  icon: LucideIcon;
  title: string;
  text: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center text-center gap-3 py-16 px-6">
      <div className="grid place-items-center h-14 w-14 rounded-pill bg-fill text-ink-secondary">
        <Icon size={24} {...ICON} />
      </div>
      <h3 className="text-headline text-ink">{title}</h3>
      <p className="text-body text-ink-muted max-w-xs">{text}</p>
      {action}
    </div>
  );
}

export function Skeleton({ className, style }: { className?: string; style?: React.CSSProperties }) {
  return <div className={cx("bg-fill-strong animate-pulse", className)} style={style} />;
}

export function Badge({
  children,
  tone = "neutral",
}: {
  children: ReactNode;
  tone?: "neutral" | "media" | "signal";
}) {
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1 h-5 px-1.5 rounded-pill text-micro whitespace-nowrap",
        tone === "neutral" && "bg-fill text-ink-secondary",
        tone === "media" && "bg-media-overlay text-media-on backdrop-blur-sm",
        tone === "signal" && "bg-signal text-bg"
      )}
    >
      {children}
    </span>
  );
}

export function Dot() {
  return <span className="inline-block h-2 w-2 rounded-pill bg-signal shrink-0" aria-hidden />;
}
