/**
 * Contract-first TypeScript types aligned 1:1 with backend/schemas.py.
 */

export type FieldInputType =
  | "text"
  | "textarea"
  | "select"
  | "radio"
  | "checkbox"
  | "email"
  | "tel"
  | "url"
  | "number"
  | "date";

export type ATSPlatform =
  | "greenhouse"
  | "lever"
  | "ashby"
  | "workday"
  | "generic";

export type ResolutionStatus =
  | "exact"
  | "rag_match"
  | "draft"
  | "needs_review";

export type ResolutionSource =
  | "facts"
  | "resume"
  | "qa_memory"
  | "llm"
  | "none";

export interface FieldSchema {
  field_id: string;
  label: string;
  placeholder?: string | null;
  input_type: FieldInputType;
  options: string[];
  section_context?: string | null;
  required: boolean;
  current_value?: string | string[] | null;
  ats_platform: ATSPlatform;
}

export interface AutofillRequest {
  page_url?: string | null;
  ats_platform: ATSPlatform;
  fields: FieldSchema[];
}

export interface ResolvedField {
  field_id: string;
  value: string | string[] | null;
  confidence: number;
  status: ResolutionStatus;
  source: ResolutionSource;
  matched_question?: string | null;
  reason?: string | null;
}

export interface AutofillResponse {
  results: ResolvedField[];
}

export interface LearnRequest {
  question: string;
  normalized_question?: string | null;
  answer: string | string[];
  input_type: FieldInputType;
  options?: string[];
  section_context?: string | null;
  page_url?: string | null;
}

export interface LearnResponse {
  status: "learned";
  record_id: number;
  normalized_question: string;
}

export interface LearnBatchRequest {
  items: LearnRequest[];
}

export interface LearnBatchResponse {
  learned: number;
  records: LearnResponse[];
}

export interface HealthResponse {
  status: "ok";
  memory_count: number;
  llm_provider: string;
}
