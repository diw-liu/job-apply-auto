import type { ExtractedControl } from "./extractor";

function setNativeValue(
  el: HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement,
  value: string
): void {
  const proto =
    el instanceof HTMLTextAreaElement
      ? HTMLTextAreaElement.prototype
      : el instanceof HTMLSelectElement
      ? HTMLSelectElement.prototype
      : HTMLInputElement.prototype;
  const descriptor = Object.getOwnPropertyDescriptor(proto, "value");
  if (descriptor?.set) {
    descriptor.set.call(el, value);
  } else {
    el.value = value;
  }
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
  el.dispatchEvent(new Event("blur", { bubbles: true }));
}

function setNativeChecked(el: HTMLInputElement, checked: boolean): void {
  const descriptor = Object.getOwnPropertyDescriptor(
    HTMLInputElement.prototype,
    "checked"
  );
  if (descriptor?.set) {
    descriptor.set.call(el, checked);
  } else {
    el.checked = checked;
  }
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
  el.dispatchEvent(new Event("blur", { bubbles: true }));
}

function norm(s: string): string {
  return s.replace(/\s+/g, " ").trim().toLowerCase();
}

function optionTextForInput(input: HTMLInputElement): string {
  if (input.id) {
    const lbl = document.querySelector(`label[for="${CSS.escape(input.id)}"]`);
    if (lbl) return norm(lbl.textContent || "");
  }
  const wrapping = input.closest("label");
  if (wrapping) {
    const clone = wrapping.cloneNode(true) as HTMLElement;
    clone.querySelectorAll("input").forEach((n) => n.remove());
    const text = norm(clone.textContent || "");
    if (text) return text;
  }
  return norm(input.getAttribute("aria-label") || input.value);
}

export function injectFieldValue(
  control: ExtractedControl,
  value: string | string[] | null
): boolean {
  if (value === null) return false;

  const { element, groupElements, schema } = control;

  if (schema.input_type === "radio" && groupElements.length > 0) {
    const target = norm(Array.isArray(value) ? value[0] || "" : value);
    for (const radio of groupElements) {
      const optLabel = optionTextForInput(radio);
      if (optLabel === target || norm(radio.value) === target) {
        setNativeChecked(radio, true);
        return true;
      }
    }
    return false;
  }

  if (schema.input_type === "checkbox" && groupElements.length > 0) {
    const targets = new Set(
      (Array.isArray(value) ? value : [value]).map((v) => norm(v))
    );
    let anyMatched = false;
    for (const box of groupElements) {
      const optLabel = optionTextForInput(box);
      const shouldCheck =
        targets.has(optLabel) ||
        targets.has(norm(box.value)) ||
        (groupElements.length === 1 && (targets.has("yes") || targets.has("true")));
      if (shouldCheck) {
        setNativeChecked(box, true);
        anyMatched = true;
      }
    }
    return anyMatched;
  }

  if (element instanceof HTMLSelectElement) {
    const target = norm(Array.isArray(value) ? value[0] || "" : value);
    const match = Array.from(element.options).find(
      (opt) => norm(opt.textContent || "") === target || norm(opt.value) === target
    );
    if (!match) return false;
    setNativeValue(element, match.value);
    return true;
  }

  if (element instanceof HTMLInputElement || element instanceof HTMLTextAreaElement) {
    const textValue = Array.isArray(value) ? value.join(", ") : value;
    setNativeValue(element, textValue);
    return true;
  }

  return false;
}

export function readCurrentControlValue(
  control: ExtractedControl
): string | string[] | null {
  const { element, groupElements, schema } = control;

  if (schema.input_type === "radio" && groupElements.length > 0) {
    const checked = groupElements.find((r) => r.checked);
    if (!checked) return null;
    return optionTextForInputRaw(checked) || checked.value;
  }

  if (schema.input_type === "checkbox" && groupElements.length > 0) {
    const checked = groupElements
      .filter((c) => c.checked)
      .map((c) => optionTextForInputRaw(c) || c.value);
    return checked.length > 0 ? checked : null;
  }

  if (element instanceof HTMLSelectElement) {
    const opt = element.selectedOptions[0];
    if (!opt || !opt.value) return null;
    return (opt.textContent || opt.value).trim();
  }

  if (element instanceof HTMLInputElement || element instanceof HTMLTextAreaElement) {
    const v = element.value.trim();
    return v ? v : null;
  }

  return null;
}

function optionTextForInputRaw(input: HTMLInputElement): string {
  if (input.id) {
    const lbl = document.querySelector(`label[for="${CSS.escape(input.id)}"]`);
    if (lbl) return (lbl.textContent || "").replace(/\s+/g, " ").trim();
  }
  const wrapping = input.closest("label");
  if (wrapping) {
    const clone = wrapping.cloneNode(true) as HTMLElement;
    clone.querySelectorAll("input").forEach((n) => n.remove());
    const text = (clone.textContent || "").replace(/\s+/g, " ").trim();
    if (text) return text;
  }
  return (input.getAttribute("aria-label") || input.value).trim();
}
