"use client";

import React, { useState } from "react";
import { LEVEL_NAMES } from "./EvidenceCard";
import type { HypothesisDto, TripwireDto } from "@/lib/api-types";

export interface TripwireEditorProps {
  hypotheses: HypothesisDto[];
  value?: TripwireDto[];
  onChange?: (tripwires: TripwireDto[]) => void;
}

export function TripwireEditor({
  hypotheses,
  value,
  onChange,
}: TripwireEditorProps) {
  const [rows, setRows] = useState<TripwireDto[]>(value ?? []);

  const updateRows = (next: TripwireDto[]) => {
    setRows(next);
    onChange?.(next);
  };

  const addRow = () => {
    if (rows.length >= 3) return;
    const defaultHyp = hypotheses[0]?.id ?? 1;
    updateRows([
      ...rows,
      {
        hypothesis_id: defaultHyp,
        stance: "contradicts",
        min_level: 4,
        text: "",
      },
    ]);
  };

  const updateAt = (idx: number, patch: Partial<TripwireDto>) => {
    updateRows(rows.map((r, i) => (i === idx ? { ...r, ...patch } : r)));
  };

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <span className="text-sm font-medium text-stone-900">
          Tripwires (up to 3 conditions that reopen this decision)
        </span>
        <button
          type="button"
          disabled={rows.length >= 3}
          onClick={addRow}
          className="rounded border border-stone-300 bg-white px-3 py-1 text-xs font-medium text-stone-900 disabled:cursor-not-allowed disabled:opacity-50"
        >
          Add tripwire
        </button>
      </div>

      {rows.map((row, idx) => (
        <div
          key={idx}
          className="grid gap-2 rounded border border-stone-200 bg-stone-50 p-3 sm:grid-cols-4"
        >
          <label className="text-xs font-medium text-stone-800">
            Hypothesis
            <select
              value={row.hypothesis_id}
              onChange={(e) =>
                updateAt(idx, { hypothesis_id: Number(e.target.value) })
              }
              className="mt-1 w-full rounded border border-stone-300 bg-white px-2 py-1 text-xs"
            >
              {hypotheses.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.code}
                </option>
              ))}
            </select>
          </label>

          <label className="text-xs font-medium text-stone-800">
            Stance
            <select
              value={row.stance}
              onChange={(e) =>
                updateAt(idx, {
                  stance: e.target.value as "supports" | "contradicts",
                })
              }
              className="mt-1 w-full rounded border border-stone-300 bg-white px-2 py-1 text-xs"
            >
              <option value="contradicts">contradicts</option>
              <option value="supports">supports</option>
            </select>
          </label>

          <label className="text-xs font-medium text-stone-800">
            Minimum level
            <select
              value={row.min_level}
              onChange={(e) =>
                updateAt(idx, { min_level: Number(e.target.value) })
              }
              className="mt-1 w-full rounded border border-stone-300 bg-white px-2 py-1 text-xs"
            >
              {[5, 4, 3, 2, 1, 0].map((lvl) => (
                <option key={lvl} value={lvl}>
                  L{lvl} — {LEVEL_NAMES[lvl]}
                </option>
              ))}
            </select>
          </label>

          <label className="text-xs font-medium text-stone-800">
            Note
            <input
              type="text"
              value={row.text}
              onChange={(e) => updateAt(idx, { text: e.target.value })}
              placeholder="What would change your mind?"
              className="mt-1 w-full rounded border border-stone-300 bg-white px-2 py-1 text-xs"
            />
          </label>
        </div>
      ))}
    </div>
  );
}

export default TripwireEditor;
