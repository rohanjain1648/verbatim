"use client";

import React, { useState } from "react";

export interface ReviewControlsProps {
  cardId: number;
  onReview?: (
    cardId: number,
    payload: {
      action: "accept" | "reject" | "retag";
      reason?: string;
      level?: number;
      stance?: string;
    }
  ) => void;
}

export function ReviewControls({ cardId, onReview }: ReviewControlsProps) {
  const [rejecting, setRejecting] = useState(false);
  const [retagging, setRetagging] = useState(false);
  const [reason, setReason] = useState("");
  const [level, setLevel] = useState(3);

  return (
    <div className="space-y-2 border-t border-stone-200 pt-2 text-xs">
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => onReview?.(cardId, { action: "accept" })}
          className="rounded border border-stone-300 bg-stone-50 px-2.5 py-1 font-medium text-stone-900 hover:bg-stone-100"
        >
          Accept
        </button>
        <button
          type="button"
          onClick={() => {
            setRejecting((v) => !v);
            setRetagging(false);
          }}
          className="rounded border border-stone-300 bg-stone-50 px-2.5 py-1 font-medium text-stone-900 hover:bg-stone-100"
        >
          Reject
        </button>
        <button
          type="button"
          onClick={() => {
            setRetagging((v) => !v);
            setRejecting(false);
          }}
          className="rounded border border-stone-300 bg-stone-50 px-2.5 py-1 font-medium text-stone-900 hover:bg-stone-100"
        >
          Retag
        </button>
      </div>

      {rejecting && (
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <input
            type="text"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Reason for rejecting this card"
            aria-label="Reason for rejecting this card"
            className="flex-1 rounded border border-stone-300 px-2 py-1 text-xs"
          />
          <button
            type="button"
            disabled={!reason.trim()}
            onClick={() => {
              onReview?.(cardId, { action: "reject", reason: reason.trim() });
              setRejecting(false);
            }}
            className="rounded bg-stone-900 px-2.5 py-1 font-medium text-white disabled:cursor-not-allowed disabled:opacity-50"
          >
            Confirm reject
          </button>
        </div>
      )}

      {retagging && (
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <label className="inline-flex items-center gap-1">
            <span>New level</span>
            <select
              value={level}
              onChange={(e) => setLevel(Number(e.target.value))}
              className="rounded border border-stone-300 bg-white px-2 py-1"
            >
              {[0, 1, 2, 3, 4, 5].map((l) => (
                <option key={l} value={l}>
                  L{l}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            onClick={() => {
              onReview?.(cardId, { action: "retag", level });
              setRetagging(false);
            }}
            className="rounded bg-stone-900 px-2.5 py-1 font-medium text-white"
          >
            Save retag
          </button>
        </div>
      )}
    </div>
  );
}

export default ReviewControls;
