"use client";

import React from "react";
import type { VerdictFactsDto } from "@/lib/api-types";

export interface RevealProps {
  agent: VerdictFactsDto;
  withEdits?: VerdictFactsDto;
  narrative: string;
}

export function Reveal({ agent, withEdits, narrative }: RevealProps) {
  const excludedSup = agent.excluded_by_founder?.supports ?? 0;
  const excludedCon = agent.excluded_by_founder?.contradicts ?? 0;
  const editsMoved = withEdits && withEdits.verdict !== agent.verdict;

  return (
    <section className="space-y-4 rounded-card border border-stone-300/80 bg-white shadow-soft p-6">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-serif text-xl font-bold text-stone-900">
          2. Agent Verdict (computed by code)
        </h2>
        <span
          data-testid="agent-verdict"
          className="rounded border border-stone-800 bg-stone-900 px-3 py-1 text-sm font-bold text-white"
        >
          {agent.verdict}
        </span>
      </div>

      <table className="w-full border-collapse text-left text-xs tabular-nums">
        <thead>
          <tr className="border-b border-stone-200 text-stone-600">
            <th className="py-1.5">Strong supporters</th>
            <th className="py-1.5">Strong contradictors</th>
            <th className="py-1.5">Support weight (S)</th>
            <th className="py-1.5">Contradict weight (C)</th>
            <th className="py-1.5">Interviews</th>
          </tr>
        </thead>
        <tbody>
          <tr className="font-medium text-stone-900">
            <td className="py-1.5">{agent.n_strong_pos}</td>
            <td className="py-1.5">{agent.n_strong_neg}</td>
            <td className="py-1.5">{agent.S}</td>
            <td className="py-1.5">{agent.C}</td>
            <td className="py-1.5">{agent.n_interviews_total}</td>
          </tr>
        </tbody>
      </table>

      <p className="text-base leading-relaxed text-stone-900">
        {narrative}
      </p>

      <p className="text-xs text-stone-700">
        Excluded by you: {excludedSup} supporting, {excludedCon} contradicting.
      </p>

      {editsMoved && (
        <p className="rounded bg-amber-50 px-3 py-2 text-xs font-medium text-amber-950">
          With your edits: <strong>{withEdits.verdict}</strong>
        </p>
      )}
    </section>
  );
}

export default Reveal;
