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
    <main className="min-h-dvh flex items-center justify-center p-6">
      <div className="w-full max-w-sm rounded-2xl bg-surface-card border border-surface-border p-6 text-center space-y-5">
        <div className="mx-auto w-12 h-12 rounded-xl bg-zinc-800 flex items-center justify-center">
          <Lock className="w-6 h-6 text-zinc-200" />
        </div>
        <div className="space-y-1.5">
          <h1 className="text-lg font-semibold text-zinc-100">Личная библиотека</h1>
          <p className="text-sm text-zinc-400">
            Приватный доступ только для владельца через Telegram
          </p>
        </div>

        {status === "checking" && (
          <div className="flex items-center justify-center gap-2 py-4 text-sm text-zinc-300">
            <Loader2 className="w-4 h-4 animate-spin" />
            <span>Проверяю подпись Telegram...</span>
          </div>
        )}

        <div
          ref={widgetRef}
          className={status === "widget" ? "flex justify-center pt-2" : "hidden"}
        />

        {status === "error" && (
          <div className="rounded-xl bg-red-950/50 border border-red-900/60 p-3 text-sm text-red-300">
            {errorMsg}
          </div>
        )}
      </div>
    </main>
  );
}
