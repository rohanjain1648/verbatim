"use client";

import React from "react";

export interface LanguageBankEntry {
  card_id: number;
  quote: string;
  original_language: string;
  interview_pseudonym: string;
  kinds: string[];
  translation_en: string | null;
}

export interface LanguageBankProps {
  entries: LanguageBankEntry[];
}

export function LanguageBank({ entries }: LanguageBankProps) {
  return (
    <section className="space-y-3">
      <h2 className="font-serif text-xl font-bold text-stone-900">
        Customer Language Bank
      </h2>
      {entries.length === 0 ? (
        <p className="text-sm text-stone-700">No entries yet.</p>
      ) : (
        <div className="space-y-3">
          {entries.map((item) => (
            <article
              key={item.card_id}
              className="space-y-1.5 rounded-card border border-stone-300/80 bg-white shadow-soft p-4"
            >
              <blockquote className="font-quote text-[1.05rem] leading-relaxed text-stone-900">
                “{item.quote}”
              </blockquote>
              <p className="text-xs text-stone-600">
                {item.interview_pseudonym} · {item.original_language.toUpperCase()} ·{" "}
                {item.kinds.join(", ")}
              </p>
              {item.translation_en && (
                <div className="rounded bg-stone-50 p-2 text-xs text-stone-700">
                  <span className="font-semibold">
                    Machine translation (not evidence):
                  </span>{" "}
                  <em>{item.translation_en}</em>
                </div>
              )}
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

export default LanguageBank;
