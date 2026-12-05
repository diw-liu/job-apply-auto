import type { ATSPlatform, FieldInputType, FieldSchema } from "../types";
import { detectATSPlatform } from "./adapters";

export interface ExtractedControl {
  schema: FieldSchema;
  element: HTMLElement;
  groupElements: HTMLInputElement[];
}

const IGNORED_INPUT_TYPES = new Set([
  "hidden",
  "submit",
  "button",
  "reset",
  "file",
  "image",
  "password",
]);

function isVisible(el: HTMLElement): boolean {
  const style = window.getComputedStyle(el);
  if (style.display === "none" || style.visibility === "hidden") return false;
  return el.getClientRects().length > 0;
}

function cleanText(raw: string | null | undefined): string {
  return (raw || "").replace(/\s+/g, " ").trim();
}

function mapInputType(el: HTMLElement): FieldInputType {
  if (el instanceof HTMLTextAreaElement) return "textarea";
  if (el instanceof HTMLSelectElement) return "select";
  if (el instanceof HTMLInputElement) {
    switch (el.type.toLowerCase()) {
      case "email":
        return "email";
      case "tel":
        return "tel";
      case "url":
        return "url";
      case "number":
        return "number";
      case "date":
        return "date";
      case "radio":
        return "radio";
      case "checkbox":
        return "checkbox";
      default:
        return "text";
    }
  }
  return "text";
}

function findLabelForElement(el: HTMLElement, doc: Document): string {
  const id = el.getAttribute("id");
  if (id) {
    const explicit = doc.querySelector(`label[for="${CSS.escape(id)}"]`);
    if (explicit) return cleanText(explicit.textContent);
  }

  const wrapping = el.closest("label");
  if (wrapping) {
    const clone = wrapping.cloneNode(true) as HTMLElement;
    clone.querySelectorAll("input, select, textarea").forEach((n) => n.remove());
    const text = cleanText(clone.textContent);
    if (text) return text;
  }

  const labelledBy = el.getAttribute("aria-labelledby");
  if (labelledBy) {
    const parts = labelledBy
      .split(/\s+/)
      .map((refId) => cleanText(doc.getElementById(refId)?.textContent))
      .filter(Boolean);
    if (parts.length > 0) return parts.join(" ");
  }

  const ariaLabel = cleanText(el.getAttribute("aria-label"));
  if (ariaLabel) return ariaLabel;

  const container = el.closest(
    '.field, .application-question, [data-automation-id="formField"], fieldset, .form-group, [data-field]'
  );
  if (container) {
    const qLabel = container.querySelector(
      'legend, .application-label, [data-automation-id="formLabel"], label'
    );
    if (qLabel && !qLabel.contains(el)) {
      const txt = cleanText(qLabel.textContent);
      if (txt) return txt;
    }
  }

  if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) {
    if (el.placeholder) return cleanText(el.placeholder);
  }
  return cleanText(el.getAttribute("name") || el.getAttribute("id"));
}

function findOptionLabel(input: HTMLInputElement, doc: Document): string {
  const id = input.getAttribute("id");
  if (id) {
    const explicit = doc.querySelector(`label[for="${CSS.escape(id)}"]`);
    if (explicit) return cleanText(explicit.textContent);
  }
  const wrapping = input.closest("label");
  if (wrapping) {
    const clone = wrapping.cloneNode(true) as HTMLElement;
    clone.querySelectorAll("input").forEach((n) => n.remove());
    const text = cleanText(clone.textContent);
    if (text) return text;
  }
  return cleanText(input.getAttribute("aria-label") || input.value);
}

function findSectionContext(el: HTMLElement): string | null {
  const fieldset = el.closest("fieldset");
  if (fieldset) {
    const legend = fieldset.querySelector("legend");
    if (legend) return cleanText(legend.textContent);
  }

  let cursor: HTMLElement | null = el;
  while (cursor && cursor !== document.body) {
    let prev = cursor.previousElementSibling;
    while (prev) {
      if (/^H[1-4]$/.test(prev.tagName)) {
        return cleanText(prev.textContent);
      }
      const nestedHeading = prev.querySelector("h1, h2, h3, h4");
      if (nestedHeading) {
        return cleanText(nestedHeading.textContent);
      }
      prev = prev.previousElementSibling;
    }
    cursor = cursor.parentElement;
  }
  return null;
}

function findGroupLabel(firstEl: HTMLInputElement, doc: Document): string {
  const container = firstEl.closest(
    'fieldset, [role="group"], [role="radiogroup"], .field, .application-question, [data-automation-id="formField"]'
  );
  if (container) {
    const legend = container.querySelector(
      'legend, .question-title, .application-label, [data-automation-id="formLabel"]'
    );
    if (legend) return cleanText(legend.textContent);
    const labelledBy = container.getAttribute("aria-labelledby");
    if (labelledBy) {
      const ref = doc.getElementById(labelledBy);
      if (ref) return cleanText(ref.textContent);
    }
    const aria = cleanText(container.getAttribute("aria-label"));
    if (aria) return aria;
  }
  return findLabelForElement(firstEl, doc);
}

export function extractFormFields(doc: Document = document): {
  atsPlatform: ATSPlatform;
  controls: ExtractedControl[];
} {
  const atsPlatform = detectATSPlatform(window.location.href, doc);
  const rawElements = Array.from(
    doc.querySelectorAll<HTMLElement>("input, textarea, select")
  );

  const controls: ExtractedControl[] = [];
  const handledGroupKeys = new Set<string>();
  let fallbackIndex = 0;

  for (const el of rawElements) {
    if (!isVisible(el)) continue;
    if (el instanceof HTMLInputElement) {
      const t = el.type.toLowerCase();
      if (IGNORED_INPUT_TYPES.has(t)) continue;

      if (t === "radio" || t === "checkbox") {
        const groupName = el.name || el.id || `group-${fallbackIndex}`;
        const groupKey = `${t}:${groupName}`;
        if (handledGroupKeys.has(groupKey)) continue;
        handledGroupKeys.add(groupKey);

        const groupInputs = rawElements.filter(
          (cand): cand is HTMLInputElement =>
            cand instanceof HTMLInputElement &&
            cand.type.toLowerCase() === t &&
            (cand.name ? cand.name === el.name : cand === el)
        );
        const options = groupInputs.map((g) => findOptionLabel(g, doc)).filter(Boolean);
        const checkedValues = groupInputs
          .filter((g) => g.checked)
          .map((g) => findOptionLabel(g, doc) || g.value);

        const fieldId = `${t}:${groupName}`;
        const label =
          groupInputs.length === 1 && t === "checkbox"
            ? findLabelForElement(el, doc) || options[0] || groupName
            : findGroupLabel(el, doc);

        const container =
          (el.closest(
            'fieldset, [role="group"], [role="radiogroup"], .field, .application-question, [data-automation-id="formField"]'
          ) as HTMLElement | null) || el;

        controls.push({
          element: container,
          groupElements: groupInputs,
          schema: {
            field_id: fieldId,
            label,
            placeholder: null,
            input_type: t === "radio" ? "radio" : "checkbox",
            options,
            section_context: findSectionContext(el),
            required: groupInputs.some((g) => g.required),
            current_value:
              t === "checkbox" ? checkedValues : checkedValues[0] ?? null,
            ats_platform: atsPlatform,
          },
        });
        fallbackIndex += 1;
        continue;
      }
    }

    const inputType = mapInputType(el);
    const fieldId =
      el.getAttribute("id") ||
      el.getAttribute("name") ||
      `field-${fallbackIndex}`;
    fallbackIndex += 1;

    let options: string[] = [];
    let currentValue: string | null = null;
    if (el instanceof HTMLSelectElement) {
      options = Array.from(el.options)
        .map((opt) => cleanText(opt.textContent))
        .filter((txt) => txt && !/^--?\s*select/i.test(txt));
      const selected = el.selectedOptions[0];
      currentValue = selected && selected.value ? cleanText(selected.textContent) : null;
    } else if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) {
      currentValue = el.value || null;
    }

    controls.push({
      element: el,
      groupElements: [],
      schema: {
        field_id: fieldId,
        label: findLabelForElement(el, doc),
        placeholder:
          el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement
            ? el.placeholder || null
            : null,
        input_type: inputType,
        options,
        section_context: findSectionContext(el),
        required: (el as HTMLInputElement).required ?? false,
        current_value: currentValue,
        ats_platform: atsPlatform,
      },
    });
  }

  return { atsPlatform, controls };
}
