import { isStepNavigationButton } from "./dom/adapters";
import { extractFormFields, type ExtractedControl } from "./dom/extractor";
import { injectFieldValue, readCurrentControlValue } from "./dom/injector";
import type {
  AutofillRequest,
  AutofillResponse,
  LearnBatchResponse,
  LearnRequest,
  ResolutionStatus,
  ResolvedField,
} from "./types";
import { applyFieldHighlight } from "./ui/highlights";

interface FieldBaseline {
  control: ExtractedControl;
  initialValue: string | string[] | null;
  status: ResolutionStatus;
}

const baselines = new Map<string, FieldBaseline>();
let autofillActivatedOnTab = false;
let stepObserver: MutationObserver | null = null;
let debounceTimer: number | null = null;

function valuesEqual(
  a: string | string[] | null,
  b: string | string[] | null
): boolean {
  if (a === b) return true;
  if (a === null || b === null) return false;
  if (Array.isArray(a) && Array.isArray(b)) {
    return a.length === b.length && a.every((v, idx) => v === b[idx]);
  }
  return String(a).trim() === String(b).trim();
}

function sendToBackground<T>(message: unknown): Promise<T> {
  return new Promise((resolve, reject) => {
    chrome.runtime.sendMessage(message, (response) => {
      const err = chrome.runtime.lastError;
      if (err) {
        reject(new Error(err.message));
        return;
      }
      if (!response?.ok) {
        reject(new Error(response?.error || "Background request failed"));
        return;
      }
      resolve(response.data as T);
    });
  });
}

export async function runAutofill(onlyNewFields = false): Promise<{
  total: number;
  counts: Record<ResolutionStatus, number>;
}> {
  const { atsPlatform, controls } = extractFormFields(document);
  const targetControls = onlyNewFields
    ? controls.filter((c) => !baselines.has(c.schema.field_id))
    : controls;

  const counts: Record<ResolutionStatus, number> = {
    exact: 0,
    rag_match: 0,
    draft: 0,
    needs_review: 0,
  };

  if (targetControls.length === 0) {
    for (const entry of baselines.values()) {
      counts[entry.status] += 1;
    }
    return { total: baselines.size, counts };
  }

  const request: AutofillRequest = {
    page_url: window.location.href,
    ats_platform: atsPlatform,
    fields: targetControls.map((c) => c.schema),
  };

  const response = await sendToBackground<AutofillResponse>({
    type: "AUTOFILL_REQUEST",
    payload: request,
  });

  const byId = new Map<string, ResolvedField>(
    response.results.map((r) => [r.field_id, r])
  );

  for (const control of targetControls) {
    const resolved = byId.get(control.schema.field_id);
    if (!resolved) continue;

    if (resolved.value !== null) {
      injectFieldValue(control, resolved.value);
    }
    applyFieldHighlight(control.element, resolved);
    const current = readCurrentControlValue(control);
    baselines.set(control.schema.field_id, {
      control,
      initialValue: current,
      status: resolved.status,
    });
  }

  for (const entry of baselines.values()) {
    counts[entry.status] += 1;
  }

  autofillActivatedOnTab = true;
  ensureStepObserver();

  return { total: baselines.size, counts };
}

let learnInFlight = false;

export async function captureAndLearn(): Promise<{ learned: number }> {
  if (learnInFlight) return { learned: 0 };
  const items: LearnRequest[] = [];
  const pendingUpdates: Array<{
    baseline: FieldBaseline;
    value: string | string[];
  }> = [];

  for (const baseline of baselines.values()) {
    const current = readCurrentControlValue(baseline.control);
    if (current === null) continue;

    const wasUncertain =
      baseline.status === "needs_review" || baseline.status === "draft";
    const wasEdited = !valuesEqual(current, baseline.initialValue);

    if (!wasUncertain && !wasEdited) continue;
    if (!baseline.control.schema.label.trim()) continue;

    items.push({
      question: baseline.control.schema.label,
      answer: current,
      input_type: baseline.control.schema.input_type,
      options: baseline.control.schema.options,
      section_context: baseline.control.schema.section_context,
      page_url: window.location.href,
    });
    pendingUpdates.push({ baseline, value: current });
  }

  if (items.length === 0) {
    return { learned: 0 };
  }

  learnInFlight = true;
  try {
    const res = await sendToBackground<LearnBatchResponse>({
      type: "LEARN_BATCH_REQUEST",
      payload: { items },
    });
    for (const upd of pendingUpdates) {
      upd.baseline.initialValue = upd.value;
      upd.baseline.status = "rag_match";
    }
    return { learned: res.learned };
  } finally {
    learnInFlight = false;
  }
}

function ensureStepObserver(): void {
  if (stepObserver) return;
  stepObserver = new MutationObserver((mutations) => {
    if (!autofillActivatedOnTab) return;
    const hasRelevantMutation = mutations.some((m) => {
      if (m.target instanceof Element && m.target.classList.contains("jaa-badge")) {
        return false;
      }
      if (m.type === "attributes" && m.attributeName === "class") {
        const el = m.target as Element;
        if (el.hasAttribute("data-autofill-field-id")) return false;
      }
      return true;
    });
    if (!hasRelevantMutation) return;

    if (debounceTimer !== null) {
      window.clearTimeout(debounceTimer);
    }
    debounceTimer = window.setTimeout(() => {
      chrome.storage.local.get(["autoWatchSteps"], (res) => {
        const enabled = res.autoWatchSteps !== false;
        if (enabled) {
          void runAutofill(true).catch(() => undefined);
        }
      });
    }, 300);
  });
  stepObserver.observe(document.body, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ["class", "style", "hidden", "aria-hidden"],
  });
}

document.addEventListener(
  "submit",
  () => {
    if (baselines.size > 0) {
      void captureAndLearn().catch((err) => {
        console.warn("[job-apply-auto] submit learn failed:", err);
      });
    }
  },
  true
);

document.addEventListener(
  "click",
  (event) => {
    const target = event.target as Element | null;
    if (!target) return;
    const button = target.closest('button, input[type="submit"], input[type="button"], [role="button"]');
    if (button && isStepNavigationButton(button) && baselines.size > 0) {
      void captureAndLearn().catch((err) => {
        console.warn("[job-apply-auto] step learn failed:", err);
      });
    }
  },
  true
);

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (!message || typeof message !== "object") return false;

  if (message.type === "RUN_AUTOFILL") {
    runAutofill(false)
      .then((summary) => sendResponse({ ok: true, summary }))
      .catch((err: unknown) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }

  if (message.type === "CAPTURE_AND_LEARN") {
    captureAndLearn()
      .then((result) => sendResponse({ ok: true, result }))
      .catch((err: unknown) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }

  if (message.type === "GET_PAGE_STATS") {
    const counts: Record<ResolutionStatus, number> = {
      exact: 0,
      rag_match: 0,
      draft: 0,
      needs_review: 0,
    };
    for (const entry of baselines.values()) {
      counts[entry.status] += 1;
    }
    sendResponse({ ok: true, total: baselines.size, counts });
    return false;
  }

  return false;
});
