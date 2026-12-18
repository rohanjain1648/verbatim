"use client";

import React, { useState } from "react";
import { api } from "@/lib/api";

type Trace = Awaited<ReturnType<typeof api.getCardTrace>>;

export interface TracePopoverProps {
  cardId: number;
  model: string;
  promptVersion: string;
}

/** Which model and prompt produced a card, and every logged call behind it (loaded on open). */
export function TracePopover({ cardId, model, promptVersion }: TracePopoverProps) {
  const [open, setOpen] = useState(false);
  const [trace, setTrace] = useState<Trace | null>(null);
  const [error, setError] = useState<string | null>(null);

  const toggle = () => {
    const next = !open;
    setOpen(next);
    if (next && !trace) {
      api
        .getCardTrace(cardId)
        .then(setTrace)
        .catch((e: Error) => setError(e.message));
    }
  };

  return (
    <span className="relative inline-block text-xs text-stone-600">
      <button
        type="button"
        aria-expanded={open}
        onClick={toggle}
        className="underline hover:text-stone-900"
      >
        {model} · v{promptVersion}
      </button>
      {open && (
        <span
          role="dialog"
          aria-label={`Trace for card ${cardId}`}
          className="absolute left-0 z-20 mt-1 block w-72 rounded-card border border-stone-300/80 bg-white shadow-soft p-3 text-stone-800 shadow-lg"
        >
          {error && <span className="block text-red-700">{error}</span>}
          {!error && !trace && <span className="block">Loading trace…</span>}
          {trace && trace.runs.length === 0 && (
            <span className="block">No logged model calls for this card.</span>
          )}
          {trace?.runs.map((r) => (
            <span key={r.id} className="block border-b border-stone-100 py-1 last:border-0">
              <strong>{r.step}</strong> · {r.provider}:{r.model}
              <br />
              {r.tokens_in}→{r.tokens_out} tokens · {r.latency_ms} ms
              {r.cache_hit ? " · cached" : ""}
            </span>
          ))}
        </span>
      )}
    </span>
  );
}

export default TracePopover;
