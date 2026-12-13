"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { usePathname } from "next/navigation";
import type { EnrichedItemDTO } from "@/lib/search";
import { BottomNav, Toast } from "@/components/ui";
import { ItemSheet } from "@/components/ItemSheet";

export type Item = EnrichedItemDTO;

export type LibraryEvent =
  | { type: "updated"; item: Item }
  | { type: "removed"; id: string }
  | { type: "restored"; item: Item };

interface ToastState {
  message: string;
  actionLabel?: string;
  onAction?: () => void;
  ms?: number;
}

interface LibraryCtx {
  openItem: (item: Item) => void;
  emit: (e: LibraryEvent) => void;
  subscribe: (fn: (e: LibraryEvent) => void) => () => void;
  toast: (t: ToastState) => void;
}

const Ctx = createContext<LibraryCtx | null>(null);

export function useLibrary(): LibraryCtx {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useLibrary outside LibraryProvider");
  return ctx;
}

/** Keeps a page's item list in sync with edits made in the item sheet. */
export function useLiveItems(
  setItems: (fn: (prev: Item[]) => Item[]) => void,
  opts: { keep?: (item: Item) => boolean; reload?: () => void } = {}
) {
  const { subscribe } = useLibrary();
  const keepRef = useRef(opts.keep);
  keepRef.current = opts.keep;
  const reloadRef = useRef(opts.reload);
  reloadRef.current = opts.reload;
  useEffect(
    () =>
      subscribe((e) => {
        if (e.type === "restored") reloadRef.current?.();
        if (e.type === "removed") setItems((prev) => prev.filter((it) => it.id !== e.id));
        if (e.type === "updated")
          setItems((prev) =>
            prev
              .map((it) => (it.id === e.item.id ? { ...it, ...e.item, gallery: it.gallery } : it))
              .filter((it) => it.id !== e.item.id || !keepRef.current || keepRef.current(it))
          );
      }),
    [subscribe, setItems]
  );
}

export function LibraryProvider({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const [selected, setSelected] = useState<Item | null>(null);
  const [toastState, setToastState] = useState<ToastState | null>(null);
  const listeners = useRef(new Set<(e: LibraryEvent) => void>());
  const toastTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  useEffect(() => {
    const tg = (
      window as unknown as {
        Telegram?: { WebApp?: { ready?: () => void; expand?: () => void; colorScheme?: string; initData?: string } };
      }
    ).Telegram?.WebApp;
    tg?.ready?.();
    tg?.expand?.();
    const light = tg?.initData
      ? tg.colorScheme === "light"
      : window.matchMedia("(prefers-color-scheme: light)").matches;
    document.documentElement.classList.toggle("dark", !light);
  }, []);

  const subscribe = useCallback((fn: (e: LibraryEvent) => void) => {
    listeners.current.add(fn);
    return () => {
      listeners.current.delete(fn);
    };
  }, []);

  const emit = useCallback((e: LibraryEvent) => {
    listeners.current.forEach((fn) => fn(e));
    if (e.type === "updated") setSelected((s) => (s && s.id === e.item.id ? { ...s, ...e.item } : s));
    if (e.type === "removed") setSelected((s) => (s && s.id === e.id ? null : s));
  }, []);

  const toast = useCallback((t: ToastState) => {
    clearTimeout(toastTimer.current);
    setToastState(t);
    toastTimer.current = setTimeout(() => setToastState(null), t.ms ?? 3000);
  }, []);

  const close = useCallback(() => setSelected(null), []);

  const showNav = pathname !== "/login";

  return (
    <Ctx.Provider value={{ openItem: setSelected, emit, subscribe, toast }}>
      {children}
      {showNav && <BottomNav />}
      <ItemSheet item={selected} onClose={close} />
      {toastState && (
        <Toast
          message={toastState.message}
          actionLabel={toastState.actionLabel}
          onAction={
            toastState.onAction
              ? () => {
                  setToastState(null);
                  toastState.onAction?.();
                }
              : undefined
          }
          onClose={() => setToastState(null)}
        />
      )}
    </Ctx.Provider>
  );
}

export async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (res.status === 401) {
    window.location.href = "/login";
    throw new Error("unauthorized");
  }
  if (!res.ok) throw new Error(`${res.status}`);
  return res.json() as Promise<T>;
}
