"use client";

import React from "react";

export interface SteelmanProps {
  text: string;
  citedCardIds: number[];
  response: string;
  onResponseChange: (value: string) => void;
  required?: boolean;
}

export function Steelman({
  text,
  citedCardIds,
  response,
  onResponseChange,
  required,
}: SteelmanProps) {
  return (
    <section className="space-y-4 rounded-card border border-stone-300/80 bg-white shadow-soft p-6">
      <h2 className="font-serif text-xl font-bold text-stone-900">
        Steelman the No
      </h2>
      <p className="text-base leading-relaxed text-stone-900">
        {text}
      </p>
      {citedCardIds.length > 0 && (
        <p className="text-xs text-stone-700">
          Cited cards: {citedCardIds.map((id) => `[C${id}]`).join(" ")}
        </p>
      )}
      <label className="block text-sm font-medium text-stone-800">
        Your answer to the Steelman{" "}
        {required && <span className="text-amber-900">(required for Supported)</span>}
        <textarea
          rows={3}
          value={response}
          onChange={(e) => onResponseChange(e.target.value)}
          placeholder="Explain why the hypothesis holds despite the case against it..."
          className="mt-1.5 w-full rounded border border-stone-300 p-2.5 text-sm"
        />
      </label>
    </section>
  );
}

export default Steelman;
