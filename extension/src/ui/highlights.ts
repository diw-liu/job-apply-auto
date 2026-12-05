import type { ResolutionSource, ResolutionStatus, ResolvedField } from "../types";

const STYLE_ID = "job-apply-auto-styles";

export function ensureHighlightStyles(doc: Document = document): void {
  if (doc.getElementById(STYLE_ID)) return;
  const style = doc.createElement("style");
  style.id = STYLE_ID;
  style.textContent = `
    .jaa-field-confident {
      outline: 2px solid #16a34a !important;
      background-color: rgba(22, 163, 74, 0.06) !important;
      border-radius: 4px;
    }
    .jaa-field-review {
      outline: 2px solid #eab308 !important;
      background-color: rgba(234, 179, 8, 0.10) !important;
      border-radius: 4px;
    }
    .jaa-badge {
      display: inline-block;
      margin-left: 8px;
      margin-top: 4px;
      padding: 2px 6px;
      font-size: 11px;
      font-weight: 600;
      font-family: system-ui, -apple-system, sans-serif;
      border-radius: 999px;
      vertical-align: middle;
      line-height: 1.3;
    }
    .jaa-badge-confident {
      background: #dcfce7;
      color: #166534;
      border: 1px solid #86efac;
    }
    .jaa-badge-review {
      background: #fef9c3;
      color: #854d0e;
      border: 1px solid #fde047;
    }
  `;
  (doc.head || doc.documentElement).appendChild(style);
}

function badgeLabel(status: ResolutionStatus, source: ResolutionSource): string {
  if (status === "exact") {
    return source === "resume" ? "Resume Match" : "Autofilled";
  }
  if (status === "rag_match") {
    return "RAG Memory";
  }
  if (status === "draft") {
    return "AI Draft - Review";
  }
  return "Needs Review";
}

export function applyFieldHighlight(
  element: HTMLElement,
  resolved: ResolvedField
): void {
  ensureHighlightStyles(element.ownerDocument);

  element.classList.remove("jaa-field-confident", "jaa-field-review");
  element.dataset.autofillFieldId = resolved.field_id;
  element.dataset.autofillStatus = resolved.status;
  element.dataset.autofillSource = resolved.source;

  const isConfident =
    resolved.status === "exact" || resolved.status === "rag_match";
  element.classList.add(
    isConfident ? "jaa-field-confident" : "jaa-field-review"
  );

  if (resolved.reason) {
    element.title = resolved.reason;
  }

  const existingBadge = element.parentElement?.querySelector(
    `.jaa-badge[data-for="${CSS.escape(resolved.field_id)}"]`
  );
  if (existingBadge) existingBadge.remove();

  const badge = element.ownerDocument.createElement("span");
  badge.className = `jaa-badge ${
    isConfident ? "jaa-badge-confident" : "jaa-badge-review"
  }`;
  badge.dataset.for = resolved.field_id;
  badge.textContent = badgeLabel(resolved.status, resolved.source);
  if (resolved.reason) {
    badge.title = resolved.reason;
  }
  element.insertAdjacentElement("afterend", badge);
}
