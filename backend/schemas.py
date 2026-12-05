"""Contract-first Pydantic schemas shared with extension/src/types.ts."""

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class FieldInputType(str, Enum):
    TEXT = "text"
    TEXTAREA = "textarea"
    SELECT = "select"
    RADIO = "radio"
    CHECKBOX = "checkbox"
    EMAIL = "email"
    TEL = "tel"
    URL = "url"
    NUMBER = "number"
    DATE = "date"


class ATSPlatform(str, Enum):
    GREENHOUSE = "greenhouse"
    LEVER = "lever"
    ASHBY = "ashby"
    WORKDAY = "workday"
    GENERIC = "generic"


class ResolutionStatus(str, Enum):
    EXACT = "exact"
    RAG_MATCH = "rag_match"
    DRAFT = "draft"
    NEEDS_REVIEW = "needs_review"


class ResolutionSource(str, Enum):
    FACTS = "facts"
    RESUME = "resume"
    QA_MEMORY = "qa_memory"
    LLM = "llm"
    NONE = "none"


class FieldSchema(BaseModel):
    field_id: str = Field(..., min_length=1)
    label: str = ""
    placeholder: str | None = None
    input_type: FieldInputType = FieldInputType.TEXT
    options: list[str] = Field(default_factory=list)
    section_context: str | None = None
    required: bool = False
    current_value: str | list[str] | None = None
    ats_platform: ATSPlatform = ATSPlatform.GENERIC


class AutofillRequest(BaseModel):
    page_url: str | None = None
    ats_platform: ATSPlatform = ATSPlatform.GENERIC
    fields: list[FieldSchema] = Field(default_factory=list)


class ResolvedField(BaseModel):
    field_id: str
    value: str | list[str] | None = None
    confidence: float = Field(..., ge=0.0, le=1.0)
    status: ResolutionStatus
    source: ResolutionSource
    matched_question: str | None = None
    reason: str | None = None


class AutofillResponse(BaseModel):
    results: list[ResolvedField]


class LearnRequest(BaseModel):
    question: str = Field(..., min_length=1)
    normalized_question: str | None = None
    answer: str | list[str]
    input_type: FieldInputType = FieldInputType.TEXT
    options: list[str] = Field(default_factory=list)
    section_context: str | None = None
    page_url: str | None = None


class LearnResponse(BaseModel):
    status: Literal["learned"] = "learned"
    record_id: int
    normalized_question: str


class LearnBatchRequest(BaseModel):
    items: list[LearnRequest] = Field(default_factory=list)


class LearnBatchResponse(BaseModel):
    learned: int
    records: list[LearnResponse]


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    memory_count: int
    llm_provider: str
