"""Deterministic facts.yaml and resume.yaml loader and rule-based field matcher."""

from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
import re
from typing import Any

import yaml

from backend.schemas import (
    FieldInputType,
    FieldSchema,
    ResolutionSource,
    ResolutionStatus,
    ResolvedField,
)


def normalize_text(text: str) -> str:
    """Normalize labels/questions for deterministic and semantic matching."""
    cleaned = text.lower().strip()
    cleaned = re.sub(r"\(optional\)|\(required\)", " ", cleaned)
    cleaned = re.sub(r"[*?:]+", " ", cleaned)
    cleaned = re.sub(r"[^a-z0-9\s/+.-]", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


_COMPLIANCE_PATTERNS: list[tuple[re.Pattern[str], str, tuple[str, ...]]] = [
    (
        re.compile(r"\b(legally authorized|authorized to work|eligible to work|work authorization)\b"),
        "facts",
        ("work_authorization", "authorized_us"),
    ),
    (
        re.compile(r"\b(require sponsorship|visa sponsorship|need sponsorship|sponsorship)\b"),
        "facts",
        ("work_authorization", "require_sponsorship"),
    ),
    (
        re.compile(r"\b(citizenship|visa status|immigration status)\b"),
        "facts",
        ("work_authorization", "citizenship_or_visa_status"),
    ),
    (
        re.compile(r"\b(gender|sex)\b"),
        "facts",
        ("eeo", "gender"),
    ),
    (
        re.compile(r"\b(race|ethnicity|hispanic|latino)\b"),
        "facts",
        ("eeo", "race_ethnicity"),
    ),
    (
        re.compile(r"\b(veteran|military status)\b"),
        "facts",
        ("eeo", "veteran_status"),
    ),
    (
        re.compile(r"\b(disability|disabled)\b"),
        "facts",
        ("eeo", "disability_status"),
    ),
]

# Ordered from most specific to general so "current company" doesn't match "name".
_GENERAL_PATTERNS: list[tuple[re.Pattern[str], str, tuple[str, ...]]] = [
    (re.compile(r"\b(first name|given name|fname)\b"), "facts", ("identity", "first_name")),
    (re.compile(r"\b(last name|family name|surname|lname)\b"), "facts", ("identity", "last_name")),
    (re.compile(r"\b(preferred name|nickname)\b"), "facts", ("identity", "preferred_name")),
    (re.compile(r"\b(full name|your name|legal name|^name$)\b"), "facts", ("identity", "full_name")),
    (re.compile(r"\b(e-?mail|email address)\b"), "facts", ("identity", "email")),
    (re.compile(r"\b(phone|mobile|telephone|cell)\b"), "facts", ("identity", "phone")),
    (re.compile(r"\b(zip|postal code|postcode)\b"), "facts", ("identity", "postal_code")),
    (re.compile(r"\b(city|town)\b"), "facts", ("identity", "city")),
    (re.compile(r"^(state|province|state province)$|\b(state/province|home state|mailing state)\b"), "facts", ("identity", "state")),
    (re.compile(r"^(country|country of residence)$|\b(country/region|mailing country)\b"), "facts", ("identity", "country")),
    (re.compile(r"\b(location|current location|address)\b"), "facts", ("identity", "location")),
    (re.compile(r"\b(linkedin)\b"), "facts", ("links", "linkedin")),
    (re.compile(r"\b(github)\b"), "facts", ("links", "github")),
    (re.compile(r"\b(portfolio)\b"), "facts", ("links", "portfolio")),
    (re.compile(r"\b(personal website|website|homepage)\b"), "facts", ("links", "website")),
    (re.compile(r"\b(relocate|relocation)\b"), "facts", ("work_authorization", "willing_to_relocate")),
    (re.compile(r"\b(work mode|hybrid|remote preference|onsite)\b"), "facts", ("work_authorization", "work_mode_preference")),
    (re.compile(r"\b(notice period)\b"), "facts", ("work_authorization", "notice_period")),
    (re.compile(r"\b(start date|earliest start|available to start)\b"), "facts", ("work_authorization", "earliest_start_date")),
    (re.compile(r"\b(desired salary|salary expectation|expected compensation|compensation)\b"), "facts", ("compensation", "desired_salary_usd")),
    (re.compile(r"\b(referred by|referrer|employee referral)\b"), "facts", ("preferences", "referred_by")),
    (re.compile(r"\b(how did you hear|hear about us|referral source|application source)\b"), "facts", ("preferences", "how_did_you_hear")),
    (re.compile(r"\b(current company|current employer|company name)\b"), "resume", ("experience", "0", "company")),
    (re.compile(r"\b(current title|job title|current role)\b"), "resume", ("experience", "0", "title")),
    (re.compile(r"\b(university|school|college|institution)\b"), "resume", ("education", "0", "institution")),
    (re.compile(r"\b(degree)\b"), "resume", ("education", "0", "degree")),
    (re.compile(r"\b(major|field of study|discipline)\b"), "resume", ("education", "0", "field_of_study")),
    (re.compile(r"\b(graduation year|grad year)\b"), "resume", ("education", "0", "graduation_year")),
    (re.compile(r"\b(graduation date|grad date)\b"), "resume", ("education", "0", "graduation_date")),
    (re.compile(r"\b(gpa)\b"), "resume", ("education", "0", "gpa")),
]

_DECLINE_SYNONYMS = {
    "decline to self-identify",
    "decline to self identify",
    "decline to answer",
    "prefer not to say",
    "prefer not to answer",
    "i do not wish to answer",
    "i don t wish to answer",
    "choose not to disclose",
    "do not wish to disclose",
}

_NON_VETERAN_SYNONYMS = {
    "i am not a protected veteran",
    "not a protected veteran",
    "i am not a veteran",
    "no",
}

_YES_PREFIX_RE = re.compile(r"^(yes|y|true)\b")
_NO_PREFIX_RE = re.compile(r"^(no|n|false)\b")


def _dig(data: Any, path: tuple[str, ...]) -> Any:
    cur = data
    for key in path:
        if isinstance(cur, list) and key.isdigit():
            idx = int(key)
            if idx >= len(cur):
                return None
            cur = cur[idx]
        elif isinstance(cur, dict):
            if key not in cur:
                return None
            cur = cur[key]
        else:
            return None
    return cur


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    return loaded if isinstance(loaded, dict) else {}


def match_option_strict(raw_value: Any, options: list[str]) -> str | None:
    """Strict canonical synonym matching for compliance/EEO options."""
    if not options:
        return str(raw_value)

    if isinstance(raw_value, bool):
        for opt in options:
            norm = normalize_text(opt)
            if raw_value and _YES_PREFIX_RE.match(norm):
                return opt
            if not raw_value and _NO_PREFIX_RE.match(norm):
                return opt
        return None

    val_norm = normalize_text(str(raw_value))
    for opt in options:
        if normalize_text(opt) == val_norm:
            return opt

    if val_norm in _DECLINE_SYNONYMS:
        for opt in options:
            if normalize_text(opt) in _DECLINE_SYNONYMS:
                return opt

    if val_norm in _NON_VETERAN_SYNONYMS:
        for opt in options:
            if normalize_text(opt) in _NON_VETERAN_SYNONYMS:
                return opt

    return None


def match_option_general(
    raw_value: Any,
    options: list[str],
    fuzzy_threshold: float = 0.80,
) -> tuple[str | None, float]:
    """Match a general answer to options via exact, boolean, or fuzzy similarity."""
    if not options:
        return str(raw_value), 1.0

    strict = match_option_strict(raw_value, options)
    if strict is not None:
        return strict, 1.0

    val_norm = normalize_text(str(raw_value))
    best_opt: str | None = None
    best_score = 0.0
    val_tokens = set(val_norm.split())

    # Unique token-subset containment (e.g. "Hybrid" -> "Hybrid (3 days onsite)")
    if val_tokens:
        containing = [
            opt for opt in options if val_tokens.issubset(set(normalize_text(opt).split()))
        ]
        if len(containing) == 1:
            opt = containing[0]
            opt_tokens = set(normalize_text(opt).split())
            containment_score = 0.85 + 0.15 * (len(val_tokens) / max(len(opt_tokens), 1))
            if containment_score >= fuzzy_threshold:
                return opt, round(containment_score, 4)

    for opt in options:
        opt_norm = normalize_text(opt)
        seq_score = SequenceMatcher(None, val_norm, opt_norm).ratio()
        opt_tokens = set(opt_norm.split())
        if val_tokens and opt_tokens:
            overlap = len(val_tokens & opt_tokens) / max(len(val_tokens), len(opt_tokens))
        else:
            overlap = 0.0
        score = max(seq_score, overlap)
        if score > best_score:
            best_score = score
            best_opt = opt

    if best_opt is not None and best_score >= fuzzy_threshold:
        return best_opt, round(best_score, 4)
    return None, round(best_score, 4)


@dataclass
class ProfileStore:
    """Loads facts.yaml and resume.yaml and resolves deterministic fields."""

    facts: dict[str, Any]
    resume: dict[str, Any]
    fuzzy_option_threshold: float = 0.80

    @classmethod
    def from_paths(
        cls,
        facts_path: Path,
        resume_path: Path,
        fuzzy_option_threshold: float = 0.80,
    ) -> "ProfileStore":
        return cls(
            facts=_load_yaml(facts_path),
            resume=_load_yaml(resume_path),
            fuzzy_option_threshold=fuzzy_option_threshold,
        )

    def is_compliance_field(self, field: FieldSchema) -> bool:
        norm = normalize_text(f"{field.label} {field.placeholder or ''}")
        return any(pattern.search(norm) for pattern, _, _ in _COMPLIANCE_PATTERNS)

    def resolve_deterministic(self, field: FieldSchema) -> ResolvedField | None:
        """
        Resolve field deterministically from facts.yaml / resume.yaml.

        Returns a ResolvedField (including an immediate NEEDS_REVIEW hard-stop
        for compliance fields that are missing or unmapped), or None if the field
        is not a known deterministic profile key.
        """
        norm = normalize_text(f"{field.label} {field.placeholder or ''}")
        if not norm and field.input_type == FieldInputType.EMAIL:
            norm = "email"
        elif not norm and field.input_type == FieldInputType.TEL:
            norm = "phone"

        for pattern, source_name, path in _COMPLIANCE_PATTERNS:
            if pattern.search(norm):
                data = self.facts if source_name == "facts" else self.resume
                raw = _dig(data, path)
                if raw is None or (isinstance(raw, str) and not raw.strip()):
                    return ResolvedField(
                        field_id=field.field_id,
                        value=None,
                        confidence=0.0,
                        status=ResolutionStatus.NEEDS_REVIEW,
                        source=ResolutionSource.NONE,
                        reason=f"Compliance fact '{'.'.join(path)}' missing in facts.yaml",
                    )

                matched = match_option_strict(raw, field.options)
                if matched is None:
                    return ResolvedField(
                        field_id=field.field_id,
                        value=None,
                        confidence=0.0,
                        status=ResolutionStatus.NEEDS_REVIEW,
                        source=ResolutionSource.NONE,
                        reason="Compliance option did not match canonical synonyms",
                    )

                return ResolvedField(
                    field_id=field.field_id,
                    value=self._format_value(raw, matched, field),
                    confidence=1.0,
                    status=ResolutionStatus.EXACT,
                    source=ResolutionSource.FACTS,
                    matched_question=field.label,
                )

        if field.input_type == FieldInputType.TEXTAREA:
            return None

        for pattern, source_name, path in _GENERAL_PATTERNS:
            if pattern.search(norm):
                data = self.facts if source_name == "facts" else self.resume
                raw = _dig(data, path)
                if raw is None or (isinstance(raw, str) and not raw.strip()):
                    return None
                source = ResolutionSource.FACTS if source_name == "facts" else ResolutionSource.RESUME
                if field.options:
                    matched, score = match_option_general(
                        raw, field.options, self.fuzzy_option_threshold
                    )
                    if matched is None:
                        return ResolvedField(
                            field_id=field.field_id,
                            value=None,
                            confidence=score,
                            status=ResolutionStatus.NEEDS_REVIEW,
                            source=ResolutionSource.NONE,
                            reason="No option matched deterministic profile value",
                        )
                    return ResolvedField(
                        field_id=field.field_id,
                        value=matched,
                        confidence=score,
                        status=ResolutionStatus.EXACT,
                        source=source,
                        matched_question=field.label,
                    )
                return ResolvedField(
                    field_id=field.field_id,
                    value=self._format_value(raw, str(raw), field),
                    confidence=1.0,
                    status=ResolutionStatus.EXACT,
                    source=source,
                    matched_question=field.label,
                )

        return None

    @staticmethod
    def _format_value(raw: Any, matched: str, field: FieldSchema) -> str | list[str]:
        if field.input_type == FieldInputType.CHECKBOX and field.options:
            return [matched]
        if isinstance(raw, bool) and not field.options:
            return "Yes" if raw else "No"
        return matched

    def resume_context_summary(self) -> dict[str, Any]:
        """Return verified profile + resume payload for grounded drafting."""
        return {"facts": self.facts, "resume": self.resume}
