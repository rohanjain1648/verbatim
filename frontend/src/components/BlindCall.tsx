"use client";

import React, { useState } from "react";
import type { VerdictLabel } from "@/lib/api-types";

export const VERDICT_OPTIONS: VerdictLabel[] = [
  "Supported",
  "Contradicted",
  "Mixed",
  "Not enough evidence",
];

export interface BlindCallProps {
  onLock: (verdict: VerdictLabel, confidence: number) => void;
}

export function BlindCall({ onLock }: BlindCallProps) {
  const [verdict, setVerdict] = useState<VerdictLabel>("Supported");
  const [confidence, setConfidence] = useState<number>(70);

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onLock(verdict, confidence);
      }}
      className="space-y-5 rounded-card border border-stone-300/80 bg-white shadow-soft p-6"
    >
      <h2 className="font-serif text-xl font-bold text-stone-900">
        1. Your Blind Call (before seeing the agent’s verdict)
      </h2>
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium text-stone-800">
          What does the evidence say?
        </legend>
        <div className="grid gap-2 sm:grid-cols-2">
          {VERDICT_OPTIONS.map((option) => (
            <label
              key={option}
              className="flex items-center gap-2 rounded border border-stone-200 bg-stone-50 px-3 py-2 text-sm font-medium text-stone-900"
            >
              <input
                type="radio"
                name="blind_verdict"
                value={option}
                checked={verdict === option}
                onChange={() => setVerdict(option)}
              />
              <span>{option}</span>
            </label>
          ))}
        </div>
      </fieldset>

      <label className="block text-sm font-medium text-stone-800">
        Your confidence: {confidence}%
        <input
          type="range"
          min={0}
          max={100}
          value={confidence}
          onChange={(e) => setConfidence(Number(e.target.value))}
          aria-label="Blind confidence"
          className="mt-2 w-full"
        />
      </label>

      <button
        type="submit"
        className="rounded bg-stone-900 px-4 py-2 text-sm font-medium text-white hover:bg-stone-800"
      >
        Lock in my call
      </button>
    </form>
  );
}

export default BlindCall;
