"use client";

import React, { useState } from "react";

export interface ChallengeDialogProps {
  cardId: number;
  onChallenge: (
    cardId: number,
    text: string
  ) => Promise<{ outcome: "upheld" | "revised"; text: string }>;
}

export function ChallengeDialog({ cardId, onChallenge }: ChallengeDialogProps) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [result, setResult] = useState<{
    outcome: "upheld" | "revised";
    text: string;
  } | null>(null);

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="text-xs underline text-stone-700 hover:text-stone-900"
      >
        Challenge card
      </button>
    );
  }

  return (
    <div className="mt-2 space-y-2 rounded border border-stone-300 bg-stone-50 p-3 text-xs">
      <label className="block font-medium text-stone-800">
        Why do you dispute this grade?
        <input
          type="text"
          value={text}
          onChange={(e) => setText(e.target.value)}
          className="mt-1 w-full rounded border border-stone-300 bg-white px-2 py-1"
        />
      </label>
      <div className="flex gap-2">
        <button
          type="button"
          disabled={!text.trim()}
          onClick={async () => {
            const out = await onChallenge(cardId, text);
            setResult(out);
          }}
          className="rounded bg-stone-900 px-2.5 py-1 font-medium text-white disabled:opacity-50"
        >
          Submit challenge
        </button>
        <button
          type="button"
          onClick={() => setOpen(false)}
          className="rounded border border-stone-300 px-2 py-1"
        >
          Cancel
        </button>
      </div>
      {result && (
        <p className="font-medium text-stone-900">
          Outcome ({result.outcome}): {result.text}
        </p>
      )}
    </div>
  );
}

export default ChallengeDialog;
