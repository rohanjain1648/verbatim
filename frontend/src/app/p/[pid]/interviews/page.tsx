"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import AppShell from "@/components/AppShell";
import CoachingPanel from "@/components/CoachingPanel";
import ConsentGate from "@/components/ConsentGate";
import PipelineProgress from "@/components/PipelineProgress";
import SpeakerCheck, { type SpeakerTurnItem } from "@/components/SpeakerCheck";
import {
  api,
  apiFetch,
  eventsUrl,
  type CoachingNoteDto,
  type InterviewSummary,
} from "@/lib/api";
import { getByoKey, setByoKey } from "@/lib/session";
import { useScreenTelemetry } from "@/lib/telemetry";

type ProgressEvent = { interview_id: number; step: string; status: string };

const ACCEPT = ".vtt,.srt,.txt,.mp3,.m4a,.wav,.ogg,.webm,.mp4";

function SpeakerCheckLoader({ interviewId, onDone }: { interviewId: number; onDone: () => void }) {
  const [data, setData] = useState<{ turns: SpeakerTurnItem[]; raw: string[] } | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .getSpeakerCheck(interviewId)
      .then((r) => setData({ turns: r.turns, raw: r.raw_speakers }))
      .catch((e: Error) => setError(e.message));
  }, [interviewId]);

  if (error) return <p className="text-sm text-red-700">{error}</p>;
  if (!data) return <p className="text-sm text-stone-700">Loading speaker check…</p>;
  return (
    <SpeakerCheck
      interviewId={interviewId}
      turns={data.turns}
      rawSpeakers={data.raw}
      onConfirm={(payload) => {
        api
          .postSpeakerCheck(interviewId, payload)
          .then(onDone)
          .catch((e: Error) => setError(e.message));
      }}
    />
  );
}

function CoachingLoader({ interviewId }: { interviewId: number }) {
  const [notes, setNotes] = useState<CoachingNoteDto[]>([]);
  useEffect(() => {
    api.getCoaching(interviewId).then(setNotes).catch(() => {});
  }, [interviewId]);
  return <CoachingPanel notes={notes} />;
}

export default function InterviewsPage() {
  const params = useParams<{ pid: string }>();
  const pid = Number(params?.pid || 1);
  useScreenTelemetry(pid, "interviews");

  const [mode, setMode] = useState<"local" | "hosted">("local");
  const [byoKey, setByoKeyState] = useState("");
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [interviews, setInterviews] = useState<InterviewSummary[]>([]);
  const [events, setEvents] = useState<ProgressEvent[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [pasted, setPasted] = useState("");
  const [busy, setBusy] = useState(false);
  const [openCoaching, setOpenCoaching] = useState<number | null>(null);

  const refresh = useCallback(() => {
    api.listInterviews(pid).then(setInterviews).catch(() => {});
  }, [pid]);

  useEffect(() => {
    setByoKeyState(getByoKey() ?? "");
    api
      .health()
      .then((h) => setMode(h.mode))
      .catch(() => {});
    refresh();
  }, [refresh]);

  // Live pipeline progress; the list refreshes whenever an interview's pipeline settles.
  useEffect(() => {
    if (typeof EventSource === "undefined") return;
    const source = new EventSource(eventsUrl(pid));
    source.addEventListener("progress", (msg) => {
      try {
        const ev = JSON.parse((msg as MessageEvent).data) as ProgressEvent;
        setEvents((prev) => [...prev.slice(-19), ev]);
        if (ev.step === "pipeline" && ev.status !== "processing") refresh();
      } catch {
        // ignore malformed events
      }
    });
    return () => source.close();
  }, [pid, refresh]);

  const runLiveExtra = async (extraId: 1 | 2 | 3) => {
    setStatusMessage(null);
    try {
      const res = await apiFetch<{ id: number; status: string }>("/api/demo/live-run", {
        method: "POST",
        body: JSON.stringify({ extra_id: extraId }),
      });
      setStatusMessage(`Started a live run on extra_${extraId}.vtt (interview #${res.id}).`);
      refresh();
    } catch (e) {
      setStatusMessage((e as Error).message);
    }
  };

  const submit = async (meta: {
    pseudonym: string;
    segment: string;
    relationship: string;
    language: string;
    consent: boolean;
  }) => {
    setStatusMessage(null);
    setBusy(true);
    try {
      const res = file
        ? await api.uploadInterview(pid, file, meta)
        : await api.pasteInterview(pid, pasted, meta);
      setStatusMessage(`Interview #${res.id} added — processing.`);
      setFile(null);
      setPasted("");
      refresh();
    } catch (e) {
      const err = e as Error & { status?: number; detail?: unknown };
      const existing = (err.detail as { existing_id?: number } | undefined)?.existing_id;
      setStatusMessage(
        err.status === 409 && existing
          ? `This transcript is already interview #${existing}.`
          : err.message
      );
    } finally {
      setBusy(false);
    }
  };

  const retry = (iid: number) => {
    api
      .retryInterview(iid)
      .then(refresh)
      .catch((e: Error) => setStatusMessage(e.message));
  };

  return (
    <AppShell projectId={pid} active="interviews">
      <div className="max-w-3xl space-y-6">
        <h1 className="font-serif text-2xl font-bold text-stone-900">
          Interviews &amp; Transcripts
        </h1>

        {mode === "hosted" ? (
          <div className="space-y-4 rounded-card border border-stone-300/80 bg-white shadow-soft p-5">
            <h2 className="font-serif text-lg font-semibold text-stone-900">
              Try a live run on an uncached Fournil interview
            </h2>
            <p className="text-sm text-stone-700">
              Uploads of real interviews are disabled on the public demo; run the local install
              for your own transcripts.
            </p>
            <div className="flex flex-wrap gap-3">
              {([1, 2, 3] as const).map((n) => (
                <button
                  key={n}
                  type="button"
                  onClick={() => runLiveExtra(n)}
                  className="rounded bg-stone-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-stone-800"
                >
                  Try a live run (Extra {n})
                </button>
              ))}
            </div>
            <label className="block text-sm font-medium text-stone-800">
              Bring-your-own free Groq key (Stored only in this browser)
              <input
                type="password"
                value={byoKey}
                onChange={(e) => {
                  setByoKeyState(e.target.value);
                  setByoKey(e.target.value);
                }}
                placeholder="gsk_..."
                className="mt-1 w-full rounded border border-stone-300 px-3 py-1.5 text-sm"
              />
            </label>
          </div>
        ) : (
          <ConsentGate onSubmit={submit} submitDisabled={busy || (!file && !pasted.trim())}>
            <div className="space-y-3">
              <label className="block text-sm font-medium text-stone-800">
                Transcript or audio file (.vtt, .srt, .txt, or audio)
                <input
                  type="file"
                  accept={ACCEPT}
                  onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                  className="mt-1 block w-full text-sm"
                />
              </label>
              <label className="block text-sm font-medium text-stone-800">
                …or paste a transcript (&quot;Name: text&quot; per line)
                <textarea
                  rows={5}
                  value={pasted}
                  disabled={!!file}
                  onChange={(e) => setPasted(e.target.value)}
                  className="mt-1 w-full rounded border border-stone-300 p-2.5 text-sm disabled:bg-stone-100"
                />
              </label>
            </div>
          </ConsentGate>
        )}

        {statusMessage && (
          <p role="status" className="text-sm text-stone-800">
            {statusMessage}
          </p>
        )}
        <PipelineProgress events={events} />

        <section aria-label="Interviews" className="space-y-3">
          <h2 className="font-serif text-lg font-bold text-stone-900">
            Interviews ({interviews.length})
          </h2>
          {interviews.length === 0 && (
            <p className="text-sm text-stone-700">No interviews yet.</p>
          )}
          {interviews.map((iv) => (
            <article key={iv.id} className="space-y-3 rounded-card border border-stone-300/80 bg-white shadow-soft p-4">
              <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                <span className="font-medium text-stone-900">
                  #{iv.id} · {iv.pseudonym} · {iv.segment} · {iv.relationship.replace("_", " ")}
                </span>
                <span className="rounded bg-stone-100 px-2 py-0.5 text-xs font-semibold text-stone-800">
                  {iv.status.replace(/_/g, " ")}
                </span>
              </div>
              {iv.status === "failed" && (
                <div className="flex flex-wrap items-center gap-3 text-sm">
                  <p role="alert" className="text-red-700">
                    {iv.error}
                  </p>
                  <button
                    type="button"
                    onClick={() => retry(iv.id)}
                    className="rounded border border-stone-400 px-2.5 py-1 text-xs font-medium text-stone-900 hover:bg-stone-100"
                  >
                    Retry
                  </button>
                </div>
              )}
              {iv.status === "awaiting_speaker_check" && (
                <SpeakerCheckLoader interviewId={iv.id} onDone={refresh} />
              )}
              {iv.status === "done" && (
                <div>
                  <button
                    type="button"
                    aria-expanded={openCoaching === iv.id}
                    onClick={() => setOpenCoaching(openCoaching === iv.id ? null : iv.id)}
                    className="text-xs font-medium text-stone-800 underline"
                  >
                    {openCoaching === iv.id ? "Hide coaching" : "Show interviewer coaching"}
                  </button>
                  {openCoaching === iv.id && (
                    <div className="mt-2">
                      <CoachingLoader interviewId={iv.id} />
                    </div>
                  )}
                </div>
              )}
            </article>
          ))}
        </section>
      </div>
    </AppShell>
  );
}
