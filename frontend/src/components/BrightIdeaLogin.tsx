import { useCallback, useEffect, useState } from "react";

type Status = "unknown" | "logged_out" | "logged_in";

export function BrightIdeaLogin() {
  const [status, setStatus] = useState<Status>("unknown");
  const [busy, setBusy] = useState(false);

  const refreshStatus = useCallback(async () => {
    try {
      const r = await fetch("/oauth/brightidea/status", { credentials: "include" });
      const data = await r.json();
      setStatus(data.logged_in ? "logged_in" : "logged_out");
    } catch {
      setStatus("logged_out");
    }
  }, []);

  useEffect(() => {
    refreshStatus();
  }, [refreshStatus]);

  useEffect(() => {
    const onMessage = (e: MessageEvent) => {
      if (e.data && e.data.type === "brightidea-oauth") {
        setBusy(false);
        if (e.data.success) {
          setStatus("logged_in");
        } else {
          refreshStatus();
        }
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [refreshStatus]);

  const login = useCallback(() => {
    setBusy(true);
    const w = 520;
    const h = 640;
    const left = window.screenX + (window.outerWidth - w) / 2;
    const top = window.screenY + (window.outerHeight - h) / 2;
    const popup = window.open(
      "/oauth/brightidea/login",
      "brightidea-login",
      `width=${w},height=${h},left=${left},top=${top}`
    );
    // If the popup is closed without finishing, clear the busy state.
    const timer = window.setInterval(() => {
      if (popup && popup.closed) {
        window.clearInterval(timer);
        setBusy(false);
        refreshStatus();
      }
    }, 500);
  }, [refreshStatus]);

  const logout = useCallback(async () => {
    setBusy(true);
    try {
      await fetch("/oauth/brightidea/logout", { method: "POST", credentials: "include" });
    } catch {
      // ignore
    }
    setStatus("logged_out");
    setBusy(false);
  }, []);

  return (
    <div className="brightidea-login">
      <span className="settings-label">BrightIdea</span>
      {status === "logged_in" ? (
        <button type="button" className="bi-button bi-logout" onClick={logout} disabled={busy}>
          Log out
        </button>
      ) : (
        <button type="button" className="bi-button" onClick={login} disabled={busy || status === "unknown"}>
          {busy ? "Connecting…" : "Log in"}
        </button>
      )}
    </div>
  );
}
