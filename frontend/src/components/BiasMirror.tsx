"use client";

import React from "react";
import type { BiasNoteDto } from "@/lib/api-types";

export interface BiasMirrorProps {
  notes: BiasNoteDto[];
}

export function BiasMirror({ notes }: BiasMirrorProps) {
  if (!notes.length) return null;
  return (
    <section
      aria-label="Bias mirror observations"
      className="space-y-2 rounded border border-stone-300 bg-amber-50/70 p-5"
    >
      <h2 className="font-serif text-lg font-bold text-stone-900">
        Bias Mirror
      </h2>
      <ul className="space-y-1.5 text-sm text-stone-900">
        {notes.map((n, i) => (
          <li key={i}>{n.text}</li>
        ))}
      </ul>
    </section>
  );
}

export default BiasMirror;
