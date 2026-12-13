"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Lock, Loader2 } from "lucide-react";

declare global {
  interface Window {
    Telegram?: {
      WebApp?: {
        initData?: string;
        ready?: () => void;
        expand?: () => void;
      };
    };
    onTelegramAuth?: (user: Record<string, unknown>) => void;
  }
}

export default function LoginPage() {
  const router = useRouter();
  const widgetRef = useRef<HTMLDivElement | null>(null);
  const [status, setStatus] = useState<"checking" | "widget" | "error">("checking");
  const [errorMsg, setErrorMsg] = useState<string>("");

  useEffect(() => {
    const tg = window.Telegram?.WebApp;
    if (tg?.initData) {
      tg.ready?.();
      tg.expand?.();
      fetch("/api/auth/telegram-webapp", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ initData: tg.initData }),
      })
        .then(async (res) => {
          if (res.ok) {
            router.replace("/");
          } else {
            const data = await res.json().catch(() => ({}));
            setErrorMsg(data.error || "Доступ запрещён");
            setStatus("error");
          }
        })
        .catch(() => {
          setErrorMsg("Ошибка сети при авторизации");
          setStatus("error");
        });
      return;
    }

    // Regular browser: mount Telegram Login Widget
    setStatus("widget");
    window.onTelegramAuth = async (user: Record<string, unknown>) => {
      setStatus("checking");
      try {
        const res = await fetch("/api/auth/telegram-login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(user),
        });
        if (res.ok) {
          router.replace("/");
        } else {
          const data = await res.json().catch(() => ({}));
          setErrorMsg(data.error || "Доступ запрещён");
          setStatus("error");
        }
      } catch {
        setErrorMsg("Ошибка сети при входе");
        setStatus("error");
      }
    };

    const botUsername = process.env.NEXT_PUBLIC_BOT_USERNAME || "savenow4later_bot";
    if (widgetRef.current) {
      widgetRef.current.innerHTML = "";
      const script = document.createElement("script");
      script.src = "https://telegram.org/js/telegram-widget.js?22";
      script.async = true;
      script.setAttribute("data-telegram-login", botUsername);
      script.setAttribute("data-size", "large");
      script.setAttribute("data-radius", "12");
      script.setAttribute("data-onauth", "onTelegramAuth(user)");
      script.setAttribute("data-request-access", "write");
      widgetRef.current.appendChild(script);
    }
  }, [router]);

  return (
    <main className="min-h-dvh flex items-center justify-center p-6 bg-bg-subtle">
      <div className="w-full max-w-sm rounded-ds-2xl bg-panel shadow-card p-8 text-center space-y-6">
        <div className="mx-auto grid place-items-center h-14 w-14 rounded-pill bg-fill text-ink-secondary">
          <Lock size={24} strokeWidth={1.75} />
        </div>
        <div className="space-y-1.5">
          <h1 className="text-title text-ink">Save Library</h1>
          <p className="text-body text-ink-muted">Личная библиотека. Вход только для владельца через Telegram.</p>
        </div>

        {status === "checking" && (
          <div className="flex items-center justify-center gap-2 py-3 text-label text-ink-secondary">
            <Loader2 size={16} strokeWidth={1.75} className="animate-spin" />
            <span>Проверяю вход</span>
          </div>
        )}

        <div ref={widgetRef} className={status === "widget" ? "flex justify-center" : "hidden"} />

        {status === "error" && (
          <div className="rounded-ds-lg bg-danger-soft p-3 text-label text-danger">{errorMsg}</div>
        )}
      </div>
    </main>
  );
}
