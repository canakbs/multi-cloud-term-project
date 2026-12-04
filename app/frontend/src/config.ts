export interface AppConfig {
  apiBaseUrl: string;
  authMode: "entra" | "dev";
  entraClientId: string;
  entraTenantId: string;
  ga4MeasurementId: string;
}

const rawAuthMode = (import.meta.env.VITE_AUTH_MODE || "entra").toLowerCase();

export const config: AppConfig = {
  apiBaseUrl: (import.meta.env.VITE_API_BASE_URL || "http://localhost:8000").replace(/\/$/, ""),
  authMode: rawAuthMode === "dev" ? "dev" : "entra",
  entraClientId: import.meta.env.VITE_ENTRA_CLIENT_ID || "",
  entraTenantId: import.meta.env.VITE_ENTRA_TENANT_ID || "common",
  ga4MeasurementId: import.meta.env.VITE_GA4_MEASUREMENT_ID || "",
};
