"use client";

import React from "react";

export interface CoachingPanelProps {
  notes: Array<{ id?: number; kind: string; quote: string; suggestion: string }>;
}

export function CoachingPanel({ notes }: CoachingPanelProps) {
  if (!notes.length) return null;
  return (
    <section
      aria-label="Interviewer coaching notes"
      className="space-y-2 rounded-card border border-stone-300/80 bg-white shadow-soft p-4 text-xs"
    >
      <h2 className="font-serif text-base font-bold text-stone-900">
        Interviewer Coaching
      </h2>
      <ul className="space-y-1.5">
        {notes.map((n, i) => (
          <li key={n.id ?? i} className="text-stone-800">
            <strong className="uppercase">{n.kind}:</strong> “{n.quote}” —{" "}
            {n.suggestion}
          </li>
        ))}
      </ul>
    </section>
  );
}

export default CoachingPanel;
