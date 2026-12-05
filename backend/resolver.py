"""Three-tier waterfall resolution engine (Deterministic -> Local RAG -> Optional LLM)."""

from __future__ import annotations

from backend.facts_loader import ProfileStore, match_option_general
from backend.llm_fallback import DisabledDrafter, Drafter
from backend.memory_store import QAMemoryStore
from backend.schemas import (
    FieldInputType,
    FieldSchema,
    ResolutionSource,
    ResolutionStatus,
    ResolvedField,
)


class AutofillResolver:
    """Resolves extracted form fields using deterministic facts, sqlite-vec RAG, and optional LLM."""

    def __init__(
        self,
        profile: ProfileStore,
        memory: QAMemoryStore,
        drafter: Drafter | None = None,
        rag_threshold: float = 0.85,
        fuzzy_option_threshold: float = 0.80,
    ):
        self.profile = profile
        self.memory = memory
        self.drafter = drafter or DisabledDrafter()
        self.rag_threshold = rag_threshold
        self.fuzzy_option_threshold = fuzzy_option_threshold

    def resolve_field(self, field: FieldSchema) -> ResolvedField:
        # Tier 1: Deterministic facts.yaml & resume.yaml (includes compliance hard-stop)
        deterministic = self.profile.resolve_deterministic(field)
        if deterministic is not None:
            return deterministic

        # Guardrail: Never fall through to RAG or LLM for compliance/EEO fields.
        if self.profile.is_compliance_field(field):
            return ResolvedField(
                field_id=field.field_id,
                value=None,
                confidence=0.0,
                status=ResolutionStatus.NEEDS_REVIEW,
                source=ResolutionSource.NONE,
                reason="Compliance fields require explicit facts.yaml entry",
            )

        # Tier 2: Local semantic Q&A memory (sqlite-vec + all-MiniLM-L6-v2)
        query_text = field.label.strip() or (field.placeholder or "").strip()
        if query_text:
            matches = self.memory.search(query_text, top_k=1)
            if matches and matches[0].similarity >= self.rag_threshold:
                best = matches[0]
                if field.options:
                    answer_str = best.answer[0] if isinstance(best.answer, list) and best.answer else best.answer
                    matched_opt, opt_score = match_option_general(
                        answer_str, field.options, self.fuzzy_option_threshold
                    )
                    if matched_opt is None:
                        return ResolvedField(
                            field_id=field.field_id,
                            value=None,
                            confidence=best.similarity,
                            status=ResolutionStatus.NEEDS_REVIEW,
                            source=ResolutionSource.NONE,
                            matched_question=best.question,
                            reason="Memory match did not align with available options",
                        )
                    value: str | list[str] = (
                        [matched_opt]
                        if field.input_type == FieldInputType.CHECKBOX
                        else matched_opt
                    )
                    return ResolvedField(
                        field_id=field.field_id,
                        value=value,
                        confidence=min(best.similarity, opt_score),
                        status=ResolutionStatus.RAG_MATCH,
                        source=ResolutionSource.QA_MEMORY,
                        matched_question=best.question,
                    )
                return ResolvedField(
                    field_id=field.field_id,
                    value=best.answer,
                    confidence=best.similarity,
                    status=ResolutionStatus.RAG_MATCH,
                    source=ResolutionSource.QA_MEMORY,
                    matched_question=best.question,
                )

        # Tier 3: Optional strictly-grounded LLM draft for unseen free-text questions
        is_free_text = (
            field.input_type in {FieldInputType.TEXTAREA, FieldInputType.TEXT}
            and not field.options
            and bool(query_text)
        )
        if is_free_text:
            draft = self.drafter.draft(field, self.profile.resume_context_summary())
            if draft:
                return ResolvedField(
                    field_id=field.field_id,
                    value=draft,
                    confidence=0.65,
                    status=ResolutionStatus.DRAFT,
                    source=ResolutionSource.LLM,
                    reason="Draft generated from resume.yaml; review before submitting",
                )

        return ResolvedField(
            field_id=field.field_id,
            value=None,
            confidence=0.0,
            status=ResolutionStatus.NEEDS_REVIEW,
            source=ResolutionSource.NONE,
            reason="No high-confidence match found",
        )

    def resolve_all(self, fields: list[FieldSchema]) -> list[ResolvedField]:
        return [self.resolve_field(field) for field in fields]
