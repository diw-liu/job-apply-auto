"""Optional Tier 3 LLM drafting fallback (strictly grounded, zero-fabrication)."""

from __future__ import annotations

import json
from typing import Protocol

import httpx

from backend.config import Settings
from backend.schemas import FieldSchema


SYSTEM_PROMPT = (
    "You draft concise, first-person job application answers using ONLY the verified "
    "candidate facts and resume JSON provided. NEVER invent companies, titles, dates, "
    "metrics, skills, certifications, or credentials not present in the context. "
    "If the context does not support a truthful answer, reply with exactly: INSUFFICIENT_DATA"
)


class Drafter(Protocol):
    def draft(self, field: FieldSchema, context: dict) -> str | None: ...


class DisabledDrafter:
    def draft(self, field: FieldSchema, context: dict) -> str | None:
        return None


class OllamaDrafter:
    def __init__(self, base_url: str, model: str, timeout: float = 30.0):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def draft(self, field: FieldSchema, context: dict) -> str | None:
        prompt = _build_user_prompt(field, context)
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(
                    f"{self.base_url}/api/chat",
                    json={
                        "model": self.model,
                        "stream": False,
                        "messages": [
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": prompt},
                        ],
                    },
                )
                resp.raise_for_status()
                text = (resp.json().get("message") or {}).get("content", "").strip()
        except Exception:
            return None
        return _sanitize_draft(text)


class GeminiDrafter:
    def __init__(self, api_key: str, model: str, timeout: float = 30.0):
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def draft(self, field: FieldSchema, context: dict) -> str | None:
        if not self.api_key:
            return None
        prompt = f"{SYSTEM_PROMPT}\n\n{_build_user_prompt(field, context)}"
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent?key={self.api_key}"
        )
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(
                    url,
                    json={"contents": [{"parts": [{"text": prompt}]}]},
                )
                resp.raise_for_status()
                candidates = resp.json().get("candidates") or []
                parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
                text = (parts[0].get("text") or "").strip() if parts else ""
        except Exception:
            return None
        return _sanitize_draft(text)


def _build_user_prompt(field: FieldSchema, context: dict) -> str:
    section = f"\nSection context: {field.section_context}" if field.section_context else ""
    return (
        f"Question: {field.label}{section}\n\n"
        f"Verified Candidate Context (JSON):\n{json.dumps(context, indent=2)}\n\n"
        "Write a concise, truthful 2-4 sentence draft answer using only the JSON above."
    )


def _sanitize_draft(text: str) -> str | None:
    if not text or "INSUFFICIENT_DATA" in text:
        return None
    return text


def build_drafter(settings: Settings) -> Drafter:
    if settings.llm_provider == "ollama":
        return OllamaDrafter(settings.ollama_base_url, settings.ollama_model)
    if settings.llm_provider == "gemini":
        return GeminiDrafter(settings.gemini_api_key, settings.gemini_model)
    return DisabledDrafter()
