/**
 * OpenAPI-derived wire types for the Verbatim backend API (`npm run gen:api`).
 */

export type VerdictLabel =
  | "Supported"
  | "Contradicted"
  | "Mixed"
  | "Not enough evidence";

export type Stance = "supports" | "contradicts" | "neutral";
export type CardStatus = "pending" | "accepted" | "rejected" | "edited";

export interface CostSummary {
  tokens_in: number;
  tokens_out: number;
  calls: number;
  cache_hits: number;
  euros: string;
  by_step: Array<{ step: string; tokens: number; calls: number }>;
  by_model: Array<{ provider: string; model: string; tokens: number; calls: number }>;
  fallbacks: number;
}

export interface ProjectDto {
  id: number;
  name: string;
  idea: string;
  segments: string[];
  privacy_mode: "standard" | "sensitive";
  interviewer_name: string | null;
}

export interface HypothesisDto {
  id: number;
  project_id: number;
  code: string;
  statement: string;
  type: "problem" | "customer" | "solution" | "wtp";
  k_threshold: number;
  falsify_text: string;
  prior_confidence: number;
  locked_at: string | null;
  version: number;
  history: Array<{
    version?: number;
    statement?: string;
    k_threshold?: number;
    falsify_text?: string;
    at?: string;
    event?: string;
  }>;
  new_evidence?: boolean;
}

export interface EvidenceCardDto {
  id: number;
  interview_id: number;
  interview_pseudonym: string;
  segment?: string;
  relationship?: string;
  language?: string;
  turn_ids: number[];
  char_span: [number, number];
  start_s: number | null;
  quote: string;
  hypothesis_id: number | null;
  hypothesis_code: string | null;
  stance: Stance;
  level: number;
  kinds: string[];
  rationale: string;
  confidence: number;
  model: string;
  prompt_version: string;
  second_opinion: Record<string, unknown> | null;
  needs_eye: boolean;
  founder_status: CardStatus;
  founder_reason: string | null;
  founder_hypothesis_id: number | null;
  founder_stance: Stance | null;
  founder_level: number | null;
  translation_en: string | null;
}

export interface VerdictFactsDto {
  verdict: VerdictLabel;
  S: number;
  C: number;
  n_strong_pos: number;
  n_strong_neg: number;
  n_interviews_total: number;
  n_counted_cards?: number;
  warnings: string[];
  cited_card_ids: number[];
  excluded_by_founder: { supports: number; contradicts: number };
  k?: number;
}

export interface BiasNoteDto {
  kind: string;
  hypothesis_code?: string | null;
  text: string;
  evidence: Record<string, unknown>;
}

export interface RoundDto {
  id: number;
  hypothesis_id: number;
  hypothesis_code: string;
  round_no: number;
  status: "awaiting_blind" | "revealed" | "final";
  founder_blind: { verdict: VerdictLabel; confidence: number } | null;
  agent?: VerdictFactsDto;
  with_edits?: VerdictFactsDto;
  narrative?: string;
  steelman?: { text: string; cited_card_ids: number[] };
  excluded_by_founder?: { supports: number; contradicts: number };
  bias_notes?: BiasNoteDto[];
  disagreement?: boolean;
  snapshot_at?: string | null;
  founder_final?: { verdict: VerdictLabel; confidence: number } | null;
  founder_response?: string | null;
}

export interface TripwireDto {
  hypothesis_id: number;
  hypothesis_code?: string | null;
  stance: "supports" | "contradicts";
  min_level: number;
  text: string;
  status?: "armed" | "triggered";
  triggered_by?: number | null;
}

export interface DecisionDto {
  id: number;
  choice: "persevere" | "pivot" | "test_more" | "kill";
  rationale: string;
  at: string;
  status: "open" | "reopened" | "superseded";
  tripwires: TripwireDto[];
}

export interface ActionDto {
  id: number;
  kind: "email_draft" | "share_report";
  status: "pending" | "approved" | "rejected" | "exported";
  decided_at: string | null;
  payload: {
    project_id?: number;
    interview_id?: number;
    subject?: string;
    body?: string;
  };
}
