"use client";

import React, { useState } from "react";
import type { HypothesisDto } from "@/lib/api-types";

export interface HypothesisFormProps {
  hypothesis?: HypothesisDto;
  onSave: (data: {
    statement: string;
    type: "problem" | "customer" | "solution" | "wtp";
    k_threshold: number;
    falsify_text: string;
    prior_confidence: number;
  }) => void;
  onLint?: (
    statement: string
  ) => Promise<Array<{ kind: string; text: string }>>;
}

export function HypothesisForm({
  hypothesis,
  onSave,
  onLint,
}: HypothesisFormProps) {
  const [statement, setStatement] = useState(hypothesis?.statement ?? "");
  const [type, setType] = useState<"problem" | "customer" | "solution" | "wtp">(
    hypothesis?.type ?? "problem"
  );
  const [kThreshold, setKThreshold] = useState(hypothesis?.k_threshold ?? 3);
  const [falsifyText, setFalsifyText] = useState(hypothesis?.falsify_text ?? "");
  const [priorConfidence, setPriorConfidence] = useState(
    hypothesis?.prior_confidence ?? 70
  );
  const [suggestions, setSuggestions] = useState<
    Array<{ kind: string; text: string }>
  >([]);
  const [showHistory, setShowHistory] = useState(false);

  const isLocked = Boolean(hypothesis?.locked_at);

  const handleLint = async () => {
    if (!onLint) return;
    const res = await onLint(statement);
    setSuggestions(res);
  };

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSave({
          statement,
          type,
          k_threshold: kThreshold,
          falsify_text: falsifyText,
          prior_confidence: priorConfidence,
        });
      }}
      className="space-y-4 rounded-card border border-stone-300/80 bg-white shadow-soft p-5"
    >
      {isLocked && (
        <div className="flex items-center justify-between rounded bg-amber-50 px-3 py-2 text-xs font-medium text-amber-900">
          <span>Locked — edits are versioned (v{hypothesis?.version ?? 1})</span>
          {(hypothesis?.history?.length ?? 0) > 0 && (
            <button
              type="button"
              onClick={() => setShowHistory((v) => !v)}
              className="underline"
            >
              {showHistory ? "Hide history" : "View history"}
            </button>
          )}
        </div>
      )}

      <label className="block text-sm font-medium text-stone-800">
        Hypothesis statement
        <input
          type="text"
          value={statement}
          onChange={(e) => setStatement(e.target.value)}
          required
          className="mt-1 w-full rounded border border-stone-300 px-3 py-1.5 text-sm"
        />
      </label>

      <div className="grid gap-4 sm:grid-cols-3">
        <label className="block text-sm font-medium text-stone-800">
          Type
          <select
            value={type}
            onChange={(e) =>
              setType(e.target.value as "problem" | "customer" | "solution" | "wtp")
            }
            className="mt-1 w-full rounded border border-stone-300 bg-white px-3 py-1.5 text-sm"
          >
            <option value="problem">Problem</option>
            <option value="customer">Customer</option>
            <option value="solution">Solution</option>
            <option value="wtp">Willingness to pay</option>
          </select>
        </label>

        <label className="block text-sm font-medium text-stone-800">
          Minimum strong interviewees (k)
          <input
            type="number"
            min={1}
            max={10}
            value={kThreshold}
            onChange={(e) => setKThreshold(Number(e.target.value))}
            className="mt-1 w-full rounded border border-stone-300 px-3 py-1.5 text-sm"
          />
        </label>

        <label className="block text-sm font-medium text-stone-800">
          Prior confidence: {priorConfidence}%
          <input
            type="range"
            min={0}
            max={100}
            value={priorConfidence}
            onChange={(e) => setPriorConfidence(Number(e.target.value))}
            aria-label="Prior confidence"
            className="mt-2 w-full"
          />
        </label>
      </div>

      <label className="block text-sm font-medium text-stone-800">
        What would falsify this?
        <input
          type="text"
          value={falsifyText}
          onChange={(e) => setFalsifyText(e.target.value)}
          className="mt-1 w-full rounded border border-stone-300 px-3 py-1.5 text-sm"
        />
      </label>

      {suggestions.length > 0 && (
        <ul
          aria-label="Hypothesis lint suggestions"
          className="space-y-1 rounded border border-stone-200 bg-stone-50 p-3 text-xs text-stone-800"
        >
          {suggestions.map((s, i) => (
            <li key={i}>
              <strong>{s.kind}:</strong> {s.text}
            </li>
          ))}
        </ul>
      )}

      {showHistory && hypothesis?.history && (
        <div className="rounded border border-stone-200 bg-stone-50 p-3 text-xs">
          <p className="font-semibold text-stone-800">Previous versions</p>
          <ul className="mt-1 space-y-1">
            {hypothesis.history.map((h, i) => (
              <li key={i}>
                v{h.version}: {h.statement} (k={h.k_threshold})
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="flex flex-wrap gap-3">
        <button
          type="button"
          onClick={handleLint}
          className="rounded border border-stone-300 px-3 py-1.5 text-sm font-medium text-stone-800 hover:bg-stone-100"
        >
          Check my hypothesis
        </button>
        <button
          type="submit"
          className="rounded bg-stone-900 px-4 py-1.5 text-sm font-medium text-white hover:bg-stone-800"
        >
          Save hypothesis
        </button>
      </div>
    </form>
  );
}

export default HypothesisForm;
