"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Lock, Loader2, Send } from "lucide-react";
import { Button } from "@/components/ui";

declare global {
  interface Window {
    Telegram?: {
      WebApp?: {
        initData?: string;
        ready?: () => void;
        expand?: () => void;
      };
    };
  }
}

export default function LoginPage() {
  const router = useRouter();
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
            setErrorMsg(res.status === 403 ? "Only the library’s owner can sign in. Use the Telegram account that owns it." : "Couldn’t sign in right now. Try again later.");
            setStatus("error");
          }
        })
        .catch(() => {
          setErrorMsg("Couldn’t sign in. Check your connection and try again.");
          setStatus("error");
        });
      return;
    }

    const signIn = async (user: Record<string, unknown>) => {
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
          setErrorMsg(
            res.status === 403
              ? "Only the library’s owner can sign in. Use the Telegram account that owns it."
              : "Sign-in isn’t working right now. Try again later."
          );
          setStatus("error");
        }
      } catch {
        setErrorMsg("Couldn’t sign in. Check your connection and try again.");
        setStatus("error");
      }
    };

    if (new URLSearchParams(window.location.search).get("handoff") === "expired") {
      history.replaceState(null, "", "/login");
      setErrorMsg("This link has expired. Open the library in Telegram and tap “Open in Safari” again.");
      setStatus("error");
      return;
    }

    // Back from oauth.telegram.org: /login#tgAuthResult=<base64 json>
    const match = window.location.hash.match(/tgAuthResult=([^&]+)/);
    if (match) {
      history.replaceState(null, "", "/login");
      try {
        const b64 = match[1].replace(/-/g, "+").replace(/_/g, "/");
        const json = decodeURIComponent(
          Array.from(atob(b64 + "===".slice((b64.length + 3) % 4)))
            .map((c) => "%" + c.charCodeAt(0).toString(16).padStart(2, "0"))
            .join("")
        );
        signIn(JSON.parse(json));
      } catch {
        setErrorMsg("Telegram didn’t finish signing you in. Try again.");
        setStatus("error");
      }
      return;
    }

    setStatus("widget");
  }, [router]);

  return (
    <main className="min-h-dvh flex items-center justify-center p-6 bg-bg-subtle">
      <div className="w-full max-w-sm rounded-ds-2xl bg-panel shadow-card p-8 text-center space-y-6">
        <div className="mx-auto grid place-items-center h-14 w-14 rounded-pill bg-fill text-ink-secondary">
          <Lock size={24} strokeWidth={1.75} />
        </div>
        <div className="space-y-1.5">
          <h1 className="text-title text-ink">Save Library</h1>
          <p className="text-body text-ink-muted">Your library of links and references. Only its owner can sign in.</p>
        </div>

        {status === "checking" && (
          <div className="flex items-center justify-center gap-2 py-3 text-label text-ink-secondary">
            <Loader2 size={16} strokeWidth={1.75} className="animate-spin" />
            <span>Signing you in…</span>
          </div>
        )}

        {status === "error" && (
          <div className="rounded-ds-lg bg-danger-soft p-3 text-label text-danger">{errorMsg}</div>
        )}

        {status !== "checking" && (
          <Button variant="primary" size="lg" block href="/api/auth/telegram-start" icon={Send}>
            Sign in with Telegram
          </Button>
        )}
      </div>
    </main>
  );
}
