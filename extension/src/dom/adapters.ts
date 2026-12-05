import type { ATSPlatform } from "../types";

export function detectATSPlatform(url: string, doc: Document): ATSPlatform {
  const lower = url.toLowerCase();
  if (lower.includes("greenhouse.io") || doc.querySelector("#application_form")) {
    return "greenhouse";
  }
  if (lower.includes("lever.co") || doc.querySelector(".application-question")) {
    return "lever";
  }
  if (lower.includes("ashbyhq.com") || doc.querySelector("[data-ashby-form]")) {
    return "ashby";
  }
  if (
    lower.includes("myworkdayjobs.com") ||
    doc.querySelector('[data-automation-id="formField"]')
  ) {
    return "workday";
  }
  return "generic";
}

export function isStepNavigationButton(el: Element): boolean {
  if (!(el instanceof HTMLElement)) return false;
  const tag = el.tagName.toLowerCase();
  const role = el.getAttribute("role");
  const isButton =
    tag === "button" ||
    (tag === "input" &&
      ["submit", "button"].includes((el as HTMLInputElement).type.toLowerCase())) ||
    role === "button";
  if (!isButton) return false;

  const text = (el.textContent || (el as HTMLInputElement).value || "").trim().toLowerCase();
  const automationId = (el.getAttribute("data-automation-id") || "").toLowerCase();
  if (automationId.includes("bottom-navigation-next") || automationId.includes("save")) {
    return true;
  }
  return /^(next|continue|save|save and continue|review|submit|apply)$/.test(text);
}
