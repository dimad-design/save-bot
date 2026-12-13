"use client";

import { useEffect, useState } from "react";
import { ChevronRight, Compass, Copy, ExternalLink } from "lucide-react";
import { Button, ICON, Sheet } from "@/components/ui";
import { useLibrary } from "@/components/library";

type TgWebApp = { initData?: string; openLink?: (url: string, opts?: { try_instant_view?: boolean }) => void };

function webApp(): TgWebApp | undefined {
  return (window as unknown as { Telegram?: { WebApp?: TgWebApp } }).Telegram?.WebApp;
}

/**
 * Only inside the Telegram Mini App: hands the session over to Safari with a
 * 5-minute link, so the site can be added to the iPhone home screen signed in.
 */
export function OpenInSafari() {
  const { toast } = useLibrary();
  const [inTelegram, setInTelegram] = useState(false);
  const [url, setUrl] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => setInTelegram(Boolean(webApp()?.initData)), []);
  if (!inTelegram) return null;

  const start = async () => {
    setBusy(true);
    try {
      const res = await fetch("/api/auth/handoff", { method: "POST" });
      if (!res.ok) throw new Error();
      setUrl(((await res.json()) as { url: string }).url);
    } catch {
      toast({ message: "Не получилось сделать ссылку, попробуйте ещё раз" });
    } finally {
      setBusy(false);
    }
  };

  const open = () => {
    if (!url) return;
    const tg = webApp();
    if (tg?.openLink) tg.openLink(url, { try_instant_view: false });
    else window.open(url, "_blank");
  };

  const copy = () =>
    url &&
    navigator.clipboard
      .writeText(url)
      .then(() => toast({ message: "Ссылка скопирована, вставьте её в Safari" }))
      .catch(() => toast({ message: "Не получилось скопировать" }));

  return (
    <>
      <button
        type="button"
        onClick={start}
        disabled={busy}
        className="mt-4 w-full flex items-center gap-3 h-14 px-4 rounded-ds-lg bg-fill hover:bg-fill-strong transition-colors duration-150 text-left"
      >
        <Compass size={20} {...ICON} className="text-ink-secondary" />
        <span className="flex-1 text-body text-ink">Открыть в Safari</span>
        <ChevronRight size={20} {...ICON} className="text-ink-muted" />
      </button>

      <Sheet
        open={url !== null}
        onClose={() => setUrl(null)}
        label="Открыть в Safari"
        footer={
          <div className="space-y-2">
            <Button variant="primary" size="lg" block icon={ExternalLink} onClick={open}>
              Открыть в Safari
            </Button>
            <Button size="lg" block icon={Copy} onClick={copy}>
              Скопировать ссылку
            </Button>
          </div>
        }
      >
        <div className="space-y-3 pb-2">
          <h2 className="text-headline text-ink">Библиотека на экране «Домой»</h2>
          <p className="text-body text-ink-secondary">
            Ссылка откроет библиотеку в Safari сразу со входом. Там нажмите «Поделиться» → «На экран „Домой“».
          </p>
          <p className="text-caption text-ink-muted">
            Ссылка действует 5 минут. Если откроется браузер внутри Telegram, нажмите в нём значок Safari
            или скопируйте ссылку и вставьте в Safari.
          </p>
        </div>
      </Sheet>
    </>
  );
}
