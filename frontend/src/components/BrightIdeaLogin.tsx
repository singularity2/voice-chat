import { useCallback, useEffect, useRef, useState } from "react";

type Status = "unknown" | "logged_out" | "logged_in";

export function BrightIdeaLogin() {
  const [status, setStatus] = useState<Status>("unknown");
  const [busy, setBusy] = useState(false);
  const [tenant, setTenant] = useState(() => localStorage.getItem("bi_tenant") || "");
  const pollRef = useRef<number | null>(null);

  const refreshStatus = useCallback(async () => {
    try {
      const r = await fetch("/oauth/brightidea/status", { credentials: "include" });
      const data = await r.json();
      const loggedIn = !!data.logged_in;
      setStatus(loggedIn ? "logged_in" : "logged_out");
      return loggedIn;
    } catch {
      setStatus("logged_out");
      return false;
    }
  }, []);

  useEffect(() => { refreshStatus(); }, [refreshStatus]);

  const stopPolling = useCallback(() => {
    if (pollRef.current !== null) {
      window.clearInterval(pollRef.current);
      pollRef.current = null;
    }
  }, []);

  useEffect(() => stopPolling, [stopPolling]);

  const authorize = useCallback(() => {
    setBusy(true);
    if (tenant.trim()) localStorage.setItem("bi_tenant", tenant.trim());

    const w = 520, h = 640;
    const left = window.screenX + (window.outerWidth - w) / 2;
    const top = window.screenY + (window.outerHeight - h) / 2;
    const popup = window.open(
      "/oauth/brightidea/login",
      "brightidea-login",
      `width=${w},height=${h},left=${left},top=${top}`
    );

    stopPolling();
    pollRef.current = window.setInterval(async () => {
      if (popup && popup.closed) {
        await new Promise((r) => setTimeout(r, 1000));
        await refreshStatus();
        stopPolling();
        setBusy(false);
        return;
      }
      const loggedIn = await refreshStatus();
      if (loggedIn) {
        stopPolling();
        setBusy(false);
        if (popup && !popup.closed) popup.close();
      }
    }, 1500);
  }, [refreshStatus, stopPolling, tenant]);

  const disconnect = useCallback(async () => {
    setBusy(true);
    try {
      await fetch("/oauth/brightidea/logout", { method: "POST", credentials: "include" });
    } catch { /* ignore */ }
    setStatus("logged_out");
    setBusy(false);
  }, []);

  if (status === "unknown") return null;

  if (status === "logged_in") {
    return (
      <div className="brightidea-login">
        <span className="settings-label">BrightIdea</span>
        <button type="button" className="bi-button bi-logout" onClick={disconnect} disabled={busy}>
          Disconnect
        </button>
      </div>
    );
  }

  const tenantUrl = tenant.trim() ? `https://${tenant.trim()}.brightidea.com` : "";

  return (
    <div className="brightidea-login">
      <span className="settings-label">BrightIdea</span>
      <div className="bi-login-row">
        <input
          className="bi-tenant-input"
          placeholder="company"
          value={tenant}
          onChange={(e) => setTenant(e.target.value)}
        />
        <span className="bi-tenant-suffix">.brightidea.com</span>
      </div>
      <div className="bi-login-row">
        {tenantUrl ? (
          <a className="bi-button bi-signin" href={tenantUrl} target="_blank" rel="noopener">
            Sign in
          </a>
        ) : (
          <button type="button" className="bi-button" disabled>Sign in</button>
        )}
        <button
          type="button"
          className="bi-button"
          onClick={authorize}
          disabled={busy || status === "unknown"}
        >
          {busy ? "Connecting…" : "Connect"}
        </button>
      </div>
    </div>
  );
}
