"use client";

import React, { useState } from "react";
import type { EvidenceCardDto } from "@/lib/api-types";
import TracePopover from "./TracePopover";

export const LEVEL_NAMES: Record<number, string> = {
  5: "Commitment / money",
  4: "Specific past behaviour",
  3: "Current workaround",
  2: "Opinion",
  1: "Hypothetical",
  0: "Compliment",
};

export interface EvidenceCardProps {
  card: EvidenceCardDto;
  onTranslate?: (
    cardId: number
  ) => Promise<{ translation: string; label: string }>;
  onOpenTranscript?: (card: EvidenceCardDto) => void;
  children?: React.ReactNode;
}

function StanceBadge({ stance }: { stance: EvidenceCardDto["stance"] }) {
  if (stance === "supports") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-emerald-300 bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-900">
        <svg aria-hidden="true" width="12" height="12" viewBox="0 0 12 12" fill="none">
          <path d="M2 6.5L4.5 9L10 3" stroke="currentColor" strokeWidth="1.75" />
        </svg>
        <span>supports</span>
      </span>
    );
  }
  if (stance === "contradicts") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-amber-300 bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-950">
        <svg aria-hidden="true" width="12" height="12" viewBox="0 0 12 12" fill="none">
          <path d="M3 3L9 9M9 3L3 9" stroke="currentColor" strokeWidth="1.75" />
        </svg>
        <span>contradicts</span>
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-stone-300 bg-stone-100 px-2.5 py-0.5 text-xs font-medium text-stone-800">
      <svg aria-hidden="true" width="12" height="12" viewBox="0 0 12 12" fill="none">
        <path d="M2 6H10" stroke="currentColor" strokeWidth="1.75" />
      </svg>
      <span>neutral</span>
    </span>
  );
}

export function EvidenceCard({
  card,
  onTranslate,
  onOpenTranscript,
  children,
}: EvidenceCardProps) {
  const [translation, setTranslation] = useState<string | null>(
    card.translation_en
  );
  const effectiveLevel =
    card.founder_status === "edited" && card.founder_level !== null
      ? card.founder_level
      : card.level;

  const handleTranslate = async () => {
    if (translation || !onTranslate) return;
    const res = await onTranslate(card.id);
    setTranslation(res.translation);
  };

  return (
    <article
      className={`space-y-3 rounded-card border border-stone-300/80 border-l-[3px] bg-white p-5 shadow-soft ${
        card.stance === "supports"
          ? "border-l-emerald-500"
          : card.stance === "contradicts"
            ? "border-l-amber-500"
            : "border-l-stone-300"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <span className="font-semibold text-stone-900">
          {card.interview_pseudonym}
        </span>
        <div className="flex flex-wrap items-center gap-2">
          <StanceBadge stance={card.stance} />
          <span className="rounded-full border border-stone-300 bg-stone-100 px-2.5 py-0.5 font-medium text-stone-800">
            L{effectiveLevel} · {LEVEL_NAMES[effectiveLevel] ?? "Opinion"}
          </span>
          {card.needs_eye && (
            <span className="rounded-full border border-amber-400 bg-amber-100 px-2.5 py-0.5 font-semibold text-amber-950">
              Needs your eye
            </span>
          )}
        </div>
      </div>

      <blockquote className="font-quote text-[1.075rem] leading-[1.6] text-stone-900">
        “{card.quote}”
      </blockquote>

      {card.founder_status === "edited" && card.founder_level !== null && (
        <p className="text-xs font-medium text-stone-700">
          Model: L{card.level} · You: L{card.founder_level}
        </p>
      )}

      {translation && (
        <div className="rounded border border-stone-200 bg-stone-50 p-3 text-xs text-stone-700">
          <p className="font-semibold text-stone-800">
            Machine translation (not evidence)
          </p>
          <p className="mt-0.5 italic">{translation}</p>
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3 pt-1 text-xs">
        {onOpenTranscript && (
          <button
            type="button"
            onClick={() => onOpenTranscript(card)}
            className="text-stone-700 underline decoration-stone-300 underline-offset-4 transition-colors hover:text-stone-900 hover:decoration-stone-900"
          >
            View in transcript
          </button>
        )}
        {!translation && (
          <button
            type="button"
            onClick={handleTranslate}
            className="text-stone-700 underline decoration-stone-300 underline-offset-4 transition-colors hover:text-stone-900 hover:decoration-stone-900"
          >
            Translate
          </button>
        )}
        <TracePopover cardId={card.id} model={card.model} promptVersion={card.prompt_version} />
      </div>

      {children}
    </article>
  );
}

export default EvidenceCard;
