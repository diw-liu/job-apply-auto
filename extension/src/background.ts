import type {
  AutofillRequest,
  AutofillResponse,
  HealthResponse,
  LearnBatchRequest,
  LearnBatchResponse,
} from "./types";

const DEFAULT_BACKEND_URL = "http://localhost:8000";

async function getBackendUrl(): Promise<string> {
  try {
    const stored = await chrome.storage.local.get(["backendUrl"]);
    if (typeof stored.backendUrl === "string" && stored.backendUrl.trim()) {
      return stored.backendUrl.replace(/\/+$/, "");
    }
  } catch {
    // Fallback to default URL if storage unavailable
  }
  return DEFAULT_BACKEND_URL;
}

export type BackgroundMessage =
  | { type: "HEALTH_REQUEST" }
  | { type: "AUTOFILL_REQUEST"; payload: AutofillRequest }
  | { type: "LEARN_BATCH_REQUEST"; payload: LearnBatchRequest };

chrome.runtime.onMessage.addListener((message: BackgroundMessage, _sender, sendResponse) => {
  if (!message || typeof message !== "object" || !("type" in message)) {
    return false;
  }

  if (message.type === "HEALTH_REQUEST") {
    getBackendUrl()
      .then((base) => fetch(`${base}/health`))
      .then(async (res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = (await res.json()) as HealthResponse;
        sendResponse({ ok: true, data });
      })
      .catch((err: unknown) => {
        sendResponse({ ok: false, error: String(err) });
      });
    return true;
  }

  if (message.type === "AUTOFILL_REQUEST") {
    getBackendUrl()
      .then((base) =>
        fetch(`${base}/autofill`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(message.payload),
        })
      )
      .then(async (res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = (await res.json()) as AutofillResponse;
        sendResponse({ ok: true, data });
      })
      .catch((err: unknown) => {
        sendResponse({ ok: false, error: String(err) });
      });
    return true;
  }

  if (message.type === "LEARN_BATCH_REQUEST") {
    getBackendUrl()
      .then((base) =>
        fetch(`${base}/learn/batch`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(message.payload),
        })
      )
      .then(async (res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = (await res.json()) as LearnBatchResponse;
        sendResponse({ ok: true, data });
      })
      .catch((err: unknown) => {
        sendResponse({ ok: false, error: String(err) });
      });
    return true;
  }

  return false;
});
