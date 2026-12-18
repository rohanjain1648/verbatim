"use client";

import React, { useEffect, useRef, useState } from "react";
import { api, type InterviewTurn } from "@/lib/api";
import type { EvidenceCardDto } from "@/lib/api-types";

export interface TranscriptDrawerProps {
  card: EvidenceCardDto | null;
  onClose: () => void;
}

/** The quote inside its turn: located by its text, else by the stored character span. */
function Highlighted({ text, card }: { text: string; card: EvidenceCardDto }) {
  let start = text.indexOf(card.quote);
  let end = start + card.quote.length;
  if (start < 0) {
    [start, end] = card.char_span;
    if (start < 0 || end > text.length || start >= end) return <>{text}</>;
  }
  return (
    <>
      {text.slice(0, start)}
      <mark className="rounded bg-amber-200 px-0.5 text-stone-950">{text.slice(start, end)}</mark>
      {text.slice(end)}
    </>
  );
}

export function TranscriptDrawer({ card, onClose }: TranscriptDrawerProps) {
  const [turns, setTurns] = useState<InterviewTurn[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const target = useRef<HTMLLIElement | null>(null);

  useEffect(() => {
    setTurns(null);
    setError(null);
    if (!card) return;
    api
      .getInterview(card.interview_id)
      .then((iv) => setTurns(iv.turns))
      .catch((e: Error) => setError(e.message));
  }, [card]);

  useEffect(() => {
    target.current?.scrollIntoView?.({ block: "center" });
  }, [turns]);

  if (!card) return null;
  const turnId = card.turn_ids[0] ?? 0;
  return (
    <aside
      aria-label="Transcript drawer"
      className="fixed inset-y-0 right-0 z-30 flex w-full max-w-md flex-col border-l border-stone-300 bg-white p-6 shadow-xl"
    >
      <div className="flex items-center justify-between border-b border-stone-200 pb-3">
        <h2 className="font-serif text-lg font-bold text-stone-900">
          {card.interview_pseudonym} · Turn #{turnId}
        </h2>
        <button
          type="button"
          onClick={onClose}
          className="rounded border border-stone-300 px-2.5 py-1 text-xs font-medium text-stone-800"
        >
          Close
        </button>
      </div>
      <div className="mt-4 flex-1 overflow-y-auto text-sm text-stone-800">
        {error && <p className="text-red-700">{error}</p>}
        {!turns && !error && <p>Loading transcript…</p>}
        {turns && (
          <ol className="space-y-3">
            {turns.map((t) => {
              const isTarget = card.turn_ids.includes(t.idx);
              return (
                <li
                  key={t.idx}
                  ref={t.idx === turnId ? target : undefined}
                  className={`rounded p-2 ${isTarget ? "bg-amber-50 ring-1 ring-amber-300" : ""}`}
                >
                  <p className="text-xs font-semibold uppercase text-stone-600">
                    {t.speaker}
                    {t.start_s !== null ? ` · ${t.start_s}s` : ""}
                  </p>
                  <p className="font-quote text-[1.05rem] leading-relaxed text-stone-900">
                    {isTarget ? <Highlighted text={t.text} card={card} /> : t.text}
                  </p>
                </li>
              );
            })}
          </ol>
        )}
      </div>
    </aside>
  );
}

export default TranscriptDrawer;
