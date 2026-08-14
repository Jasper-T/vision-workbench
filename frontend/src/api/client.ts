import { HttpEngineClient, normalizeBaseUrl, type EngineConnection } from "./http-engine-client";

const CONNECTION_KEY = "vision-workbench.engine-connection.v1";
const LEGACY_ORIGIN_KEY = "vision-workbench.api-origin.v1";
const configuredOrigin = import.meta.env.VITE_API_ORIGIN as string | undefined;

function defaultBaseUrl(): string {
  if (configuredOrigin) return normalizeBaseUrl(configuredOrigin);
  return ["http:", "https:"].includes(window.location.protocol) ? window.location.origin : "";
}

function loadConnection(): EngineConnection {
  try {
    const stored = window.localStorage.getItem(CONNECTION_KEY);
    if (stored) {
      const parsed = JSON.parse(stored) as Partial<EngineConnection>;
      return {
        baseUrl: normalizeBaseUrl(parsed.baseUrl ?? defaultBaseUrl()),
        token: typeof parsed.token === "string" ? parsed.token : "",
      };
    }
    const legacy = window.localStorage.getItem(LEGACY_ORIGIN_KEY);
    if (legacy !== null) return { baseUrl: normalizeBaseUrl(legacy || defaultBaseUrl()), token: "" };
  } catch {
    // Storage can be unavailable in hardened WebViews; use the deployment default.
  }
  return { baseUrl: defaultBaseUrl(), token: "" };
}

let connection = loadConnection();
export const engineClient = new HttpEngineClient(connection);
export const api = engineClient;

export function getEngineConnection(): EngineConnection {
  return { ...connection };
}

export function saveEngineConnection(next: EngineConnection): void {
  connection = {
    baseUrl: normalizeBaseUrl(next.baseUrl),
    token: next.token.trim(),
  };
  window.localStorage.setItem(CONNECTION_KEY, JSON.stringify(connection));
  window.localStorage.removeItem(LEGACY_ORIGIN_KEY);
  engineClient.configure(connection);
}

export async function downloadJobResult(jobId: string): Promise<void> {
  const { blob, filename } = await engineClient.downloadJob(jobId);
  const url = URL.createObjectURL(blob);
  try {
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    anchor.rel = "noopener";
    anchor.click();
  } finally {
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}

export { normalizeBaseUrl } from "./http-engine-client";
export type { EngineConnection } from "./http-engine-client";
