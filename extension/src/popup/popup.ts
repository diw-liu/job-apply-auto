import type { HealthResponse, ResolutionStatus } from "../types";

const statusEl = document.getElementById("backendStatus") as HTMLDivElement;
const messageEl = document.getElementById("message") as HTMLDivElement;
const autofillBtn = document.getElementById("autofillBtn") as HTMLButtonElement;
const learnBtn = document.getElementById("learnBtn") as HTMLButtonElement;
const watchStepsInput = document.getElementById("watchSteps") as HTMLInputElement;

async function getActiveTabId(): Promise<number | null> {
  const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
  return tabs[0]?.id ?? null;
}

async function refreshHealth(): Promise<void> {
  chrome.runtime.sendMessage({ type: "HEALTH_REQUEST" }, (res) => {
    if (chrome.runtime.lastError || !res?.ok) {
      statusEl.textContent = "Backend offline (start uvicorn on :8000)";
      return;
    }
    const data = res.data as HealthResponse;
    statusEl.textContent = `Connected | Memory: ${data.memory_count} | LLM: ${data.llm_provider}`;
  });
}

chrome.storage.local.get(["autoWatchSteps"], (res) => {
  watchStepsInput.checked = res.autoWatchSteps !== false;
});

watchStepsInput.addEventListener("change", () => {
  chrome.storage.local.set({ autoWatchSteps: watchStepsInput.checked });
});

autofillBtn.addEventListener("click", async () => {
  const tabId = await getActiveTabId();
  if (!tabId) return;
  messageEl.textContent = "Scanning and autofilling fields...";
  chrome.tabs.sendMessage(tabId, { type: "RUN_AUTOFILL" }, (res) => {
    if (chrome.runtime.lastError || !res?.ok) {
      messageEl.textContent = `Error: ${
        chrome.runtime.lastError?.message || res?.error || "Could not reach page"
      }`;
      return;
    }
    const counts = res.summary.counts as Record<ResolutionStatus, number>;
    messageEl.textContent = `Filled: ${counts.exact + counts.rag_match} | Review: ${
      counts.needs_review + counts.draft
    }`;
  });
});

learnBtn.addEventListener("click", async () => {
  const tabId = await getActiveTabId();
  if (!tabId) return;
  messageEl.textContent = "Saving corrections to memory...";
  chrome.tabs.sendMessage(tabId, { type: "CAPTURE_AND_LEARN" }, (res) => {
    if (chrome.runtime.lastError || !res?.ok) {
      messageEl.textContent = `Error: ${
        chrome.runtime.lastError?.message || res?.error || "Could not reach page"
      }`;
      return;
    }
    messageEl.textContent = `Learned ${res.result.learned} answer(s) into qa_memory.db.`;
    void refreshHealth();
  });
});

void refreshHealth();
