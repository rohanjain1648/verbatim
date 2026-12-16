"use client";

import React from "react";

export interface PipelineProgressProps {
  events: Array<{ interview_id: number; step: string; status: string }>;
}

export function PipelineProgress({ events }: PipelineProgressProps) {
  if (!events.length) return null;
  return (
    <div
      aria-live="polite"
      className="rounded border border-stone-300 bg-stone-50 p-3 text-xs text-stone-800"
    >
      <p className="font-semibold text-stone-900">Pipeline progress</p>
      <ul className="mt-1 space-y-1">
        {events.map((ev, i) => (
          <li key={i}>
            Interview #{ev.interview_id} · {ev.step}: <strong>{ev.status}</strong>
          </li>
        ))}
      </ul>
    </div>
  );
}

export default PipelineProgress;
