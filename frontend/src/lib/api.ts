/**
 * Typed HTTP client for the Verbatim API (Task 26).
 * Attaches `X-Verbatim-Session` on every request and `X-Groq-Key` when a BYO key is set.
 */

import { getByoKey, getSessionId } from "./session";
import type {
  ActionDto,
  CostSummary,
  DecisionDto,
  EvidenceCardDto,
  HypothesisDto,
  ProjectDto,
  RoundDto,
} from "./api-types";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, detail: unknown) {
    const msg =
      typeof detail === "string"
        ? detail
        : (detail as { detail?: string })?.detail || `HTTP ${status}`;
    super(msg);
    this.status = status;
    this.detail = detail;
  }
}

export function apiHeaders(extra?: Record<string, string>): Record<string, string> {
  const headers: Record<string, string> = {
    "X-Verbatim-Session": getSessionId(),
    ...extra,
  };
  const byo = getByoKey();
  if (byo) {
    headers["X-Groq-Key"] = byo;
  }
  return headers;
}

export async function apiFetch<T>(
  path: string,
  init: RequestInit = {}
): Promise<T> {
  // A string body is JSON; FormData sets its own multipart Content-Type (with the boundary).
  const isJsonBody = typeof init.body === "string";
  const headers = apiHeaders({
    ...(isJsonBody ? { "Content-Type": "application/json" } : {}),
    ...((init.headers as Record<string, string>) || {}),
  });
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
  });
  if (!res.ok) {
    let body: unknown = res.statusText;
    try {
      const parsed = await res.json();
      body = parsed.detail ?? parsed;
    } catch {
      // plain text
    }
    throw new ApiError(res.status, body);
  }
  if (res.headers.get("content-type")?.includes("application/json")) {
    return (await res.json()) as T;
  }
  return (await res.text()) as unknown as T;
}

export interface InterviewSummary {
  id: number;
  pseudonym: string;
  segment: string;
  relationship: string;
  language: string;
  source_type: string;
  status: "processing" | "awaiting_speaker_check" | "done" | "failed";
  error: string | null;
}

export interface InterviewTurn {
  idx: number;
  speaker: "interviewer" | "interviewee" | "unknown";
  start_s: number | null;
  end_s: number | null;
  text: string;
}

export interface CoachingNoteDto {
  id: number;
  kind: string;
  turn_ids: number[];
  quote: string;
  suggestion: string;
}

export interface InterviewMetaInput {
  pseudonym: string;
  segment: string;
  relationship: string;
  language: string;
  consent: boolean;
}

/** URL of the project's progress stream. EventSource cannot send headers, so the session rides along. */
export function eventsUrl(pid: number): string {
  return `${API_BASE}/api/projects/${pid}/events?session=${encodeURIComponent(getSessionId())}`;
}

/** Download an approved action's export with the session headers (window.open cannot send them). */
export type ExportFormat = "eml" | "mailto" | "md" | "html";

export async function exportAction(aid: number, format: ExportFormat): Promise<void> {
  if (format === "mailto") {
    const res = await apiFetch<{ url: string }>(`/api/actions/${aid}/export?format=mailto`);
    window.location.href = res.url;
    return;
  }
  const res = await fetch(`${API_BASE}/api/actions/${aid}/export?format=${format}`, {
    headers: apiHeaders(),
  });
  if (!res.ok) {
    let detail: unknown = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {
      // not JSON
    }
    throw new ApiError(res.status, detail);
  }
  const disposition = res.headers.get("content-disposition") || "";
  const name = /filename="?([^";]+)"?/.exec(disposition)?.[1] || `action-${aid}.${format}`;
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export const api = {
  health: () => apiFetch<{ status: string; mode: "local" | "hosted" }>("/api/health"),
  listProjects: () => apiFetch<ProjectDto[]>("/api/projects"),
  getCost: (pid: number) => apiFetch<CostSummary>(`/api/projects/${pid}/cost`),
  listHypotheses: (pid: number) =>
    apiFetch<HypothesisDto[]>(`/api/projects/${pid}/hypotheses`),
  createHypothesis: (pid: number, body: Partial<HypothesisDto>) =>
    apiFetch<HypothesisDto>(`/api/projects/${pid}/hypotheses`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  patchHypothesis: (hid: number, body: Partial<HypothesisDto>) =>
    apiFetch<HypothesisDto>(`/api/hypotheses/${hid}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  lintHypothesis: (hid: number) =>
    apiFetch<{ suggestions: Array<{ kind: string; text: string }> }>(
      `/api/hypotheses/${hid}/lint`,
      { method: "POST" }
    ),
  lintScript: (pid: number, script: string) =>
    apiFetch<{ flags: Array<{ text: string; kind: string; rewrite: string | null }> }>(
      `/api/projects/${pid}/lint-script`,
      { method: "POST", body: JSON.stringify({ script }) }
    ),
  getBoard: (pid: number, query = "") =>
    apiFetch<EvidenceCardDto[]>(`/api/projects/${pid}/board${query}`),
  reviewCard: (
    cid: number,
    body: {
      action: "accept" | "reject" | "retag";
      reason?: string;
      hypothesis_id?: number;
      stance?: string;
      level?: number;
    }
  ) =>
    apiFetch<EvidenceCardDto>(`/api/cards/${cid}/review`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  challengeCard: (cid: number, text: string) =>
    apiFetch<{
      outcome: "upheld" | "revised";
      text: string;
      cited_turns: number[];
      card: EvidenceCardDto;
    }>(`/api/cards/${cid}/challenge`, {
      method: "POST",
      body: JSON.stringify({ text }),
    }),
  translateCard: (cid: number) =>
    apiFetch<{ translation: string; label: string }>(`/api/cards/${cid}/translate`, {
      method: "POST",
    }),
  getCardTrace: (cid: number) =>
    apiFetch<{
      card_id: number;
      model: string;
      prompt_version: string;
      runs: Array<{
        id: number;
        step: string;
        provider: string;
        model: string;
        prompt_version: string;
        tokens_in: number;
        tokens_out: number;
        latency_ms: number;
        cache_hit: boolean;
      }>;
    }>(`/api/cards/${cid}/trace`),
  listInterviews: (pid: number) =>
    apiFetch<InterviewSummary[]>(`/api/projects/${pid}/interviews`),
  getInterview: (iid: number) =>
    apiFetch<InterviewSummary & { turns: InterviewTurn[] }>(`/api/interviews/${iid}`),
  uploadInterview: (pid: number, file: File, meta: InterviewMetaInput) => {
    const form = new FormData();
    form.append("file", file);
    Object.entries(meta).forEach(([k, v]) => form.append(k, String(v)));
    return apiFetch<{ id: number; status: string }>(`/api/projects/${pid}/interviews`, {
      method: "POST",
      body: form,
    });
  },
  pasteInterview: (pid: number, text: string, meta: InterviewMetaInput) =>
    apiFetch<{ id: number; status: string }>(`/api/projects/${pid}/interviews/paste`, {
      method: "POST",
      body: JSON.stringify({ ...meta, text }),
    }),
  getSpeakerCheck: (iid: number) =>
    apiFetch<{
      turns: Array<InterviewTurn & { raw_speaker: string | null }>;
      raw_speakers: string[];
      unknown_turns: Array<{ idx: number; text: string }>;
    }>(`/api/interviews/${iid}/speaker-check`),
  postSpeakerCheck: (
    iid: number,
    body: { interviewer_raw_speaker?: string; overrides: Record<number, string> }
  ) =>
    apiFetch<{ id: number; status: string }>(`/api/interviews/${iid}/speaker-check`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  retryInterview: (iid: number) =>
    apiFetch<{ id: number; status: string }>(`/api/interviews/${iid}/retry`, {
      method: "POST",
    }),
  getCoaching: (iid: number) =>
    apiFetch<CoachingNoteDto[]>(`/api/interviews/${iid}/coaching`),
  listRounds: (hid: number) =>
    apiFetch<Array<{ id: number; round_no: number; status: RoundDto["status"] }>>(
      `/api/hypotheses/${hid}/rounds`
    ),
  startRound: (hid: number) =>
    apiFetch<{ round_id: number; status: string }>(`/api/hypotheses/${hid}/rounds`, {
      method: "POST",
    }),
  getRound: (rid: number) => apiFetch<RoundDto>(`/api/rounds/${rid}`),
  submitBlind: (rid: number, verdict: string, confidence: number) =>
    apiFetch<RoundDto>(`/api/rounds/${rid}/blind`, {
      method: "POST",
      body: JSON.stringify({ verdict, confidence }),
    }),
  submitFinal: (
    rid: number,
    verdict: string,
    confidence: number,
    steelman_response?: string
  ) =>
    apiFetch<RoundDto>(`/api/rounds/${rid}/final`, {
      method: "POST",
      body: JSON.stringify({ verdict, confidence, steelman_response }),
    }),
  getDecision: (pid: number) =>
    apiFetch<DecisionDto | null>(`/api/projects/${pid}/decision`),
  saveDecision: (
    pid: number,
    body: {
      choice: string;
      rationale: string;
      tripwires: Array<{
        hypothesis_id: number;
        stance: string;
        min_level: number;
        text: string;
      }>;
    }
  ) =>
    apiFetch<DecisionDto>(`/api/projects/${pid}/decisions`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  startNextSteps: (pid: number) =>
    apiFetch<{
      plan: { who: string[]; questions: string[]; rationale: string };
      actions: ActionDto[];
    }>(`/api/projects/${pid}/next-steps`, { method: "POST" }),
  listActions: (pid: number) =>
    apiFetch<ActionDto[]>(`/api/projects/${pid}/actions`),
  approveAction: (aid: number) =>
    apiFetch<ActionDto>(`/api/actions/${aid}/approve`, { method: "POST" }),
  rejectAction: (aid: number) =>
    apiFetch<ActionDto>(`/api/actions/${aid}/reject`, { method: "POST" }),
  getReport: (pid: number) =>
    apiFetch<{
      project_name: string;
      idea: string;
      hypotheses: Array<Record<string, unknown>>;
      decision: Record<string, unknown> | null;
      language_bank: Array<{
        card_id: number;
        quote: string;
        original_language: string;
        interview_pseudonym: string;
        kinds: string[];
        translation_en: string | null;
      }>;
      markdown: string;
    }>(`/api/projects/${pid}/report`),
  createShare: (pid: number) =>
    apiFetch<ActionDto>(`/api/projects/${pid}/share`, { method: "POST" }),
};
