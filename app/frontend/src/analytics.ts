import { config } from "./config";

declare global {
  interface Window {
    dataLayer: unknown[];
    gtag?: (...args: unknown[]) => void;
  }
}

let initialized = false;

export function initAnalytics(): void {
  const id = config.ga4MeasurementId.trim();
  if (!id || initialized) {
    return;
  }

  window.dataLayer = window.dataLayer || [];
  // gtag.js requires the native `arguments` object in dataLayer, not a rest-parameter Array.
  window.gtag = function gtag() {
    // eslint-disable-next-line prefer-rest-params
    window.dataLayer.push(arguments);
  };
  window.gtag("js", new Date());
  window.gtag("config", id, { send_page_view: true });

  const script = document.createElement("script");
  script.async = true;
  script.src = `https://www.googletagmanager.com/gtag/js?id=${encodeURIComponent(id)}`;
  document.head.appendChild(script);
  initialized = true;
}

export type AnalyticsEventName =
  | "sign_in"
  | "upload_note"
  | "download_note"
  | "edit_note"
  | "delete_note";

export function trackEvent(
  name: AnalyticsEventName,
  params: Record<string, string | number | boolean> = {}
): void {
  if (typeof window.gtag === "function") {
    window.gtag("event", name, params);
  }
}
