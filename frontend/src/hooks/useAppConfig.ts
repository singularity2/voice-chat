import { useEffect, useState } from "react";

export interface AppConfig {
  title: string;
  logo_url: string;
  brightidea_enabled: boolean;
  default_prompt: string;
}

export function useAppConfig(): AppConfig | null {
  const [config, setConfig] = useState<AppConfig | null>(null);

  useEffect(() => {
    fetch("/app-config")
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((data: AppConfig) => setConfig(data))
      .catch((e) => console.warn("Failed to load /app-config:", e));
  }, []);

  useEffect(() => {
    if (config?.title) document.title = config.title;
  }, [config?.title]);

  return config;
}
