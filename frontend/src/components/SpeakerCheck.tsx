"use client";

import React, { useState } from "react";

export interface SpeakerTurnItem {
  idx: number;
  speaker: "interviewer" | "interviewee" | "unknown";
  raw_speaker?: string | null;
  text: string;
}

export interface SpeakerCheckProps {
  interviewId: number;
  turns: SpeakerTurnItem[];
  rawSpeakers: string[];
  onConfirm: (payload: {
    interviewer_raw_speaker?: string;
    overrides: Record<number, "interviewer" | "interviewee">;
  }) => void;
}

export function SpeakerCheck({
  interviewId,
  turns,
  rawSpeakers,
  onConfirm,
}: SpeakerCheckProps) {
  const [selectedRaw, setSelectedRaw] = useState<string>("");
  const [overrides, setOverrides] = useState<
    Record<number, "interviewer" | "interviewee">
  >({});

  const setTurnRole = (idx: number, role: "interviewer" | "interviewee") => {
    setOverrides((prev) => ({ ...prev, [idx]: role }));
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const payload: {
      interviewer_raw_speaker?: string;
      overrides: Record<number, "interviewer" | "interviewee">;
    } = { overrides };
    if (selectedRaw) {
      payload.interviewer_raw_speaker = selectedRaw;
    }
    onConfirm(payload);
  };

  return (
    <form
      onSubmit={handleSubmit}
      aria-label={`Speaker check for interview ${interviewId}`}
      className="space-y-4 rounded-card border border-stone-300/80 bg-white shadow-soft p-5"
    >
      <h2 className="font-serif text-lg font-bold text-stone-900">
        Confirm speakers before extracting evidence
      </h2>
      {rawSpeakers.length > 0 && (
        <fieldset className="space-y-2">
          <legend className="text-sm font-medium text-stone-800">
            Which speaker is you?
          </legend>
          <div className="flex flex-wrap gap-3">
            {rawSpeakers.map((name) => (
              <label key={name} className="inline-flex items-center gap-2 text-sm">
                <input
                  type="radio"
                  name="interviewer_raw_speaker"
                  value={name}
                  checked={selectedRaw === name}
                  onChange={() => setSelectedRaw(name)}
                />
                <span>{name}</span>
              </label>
            ))}
          </div>
        </fieldset>
      )}

      <div className="space-y-3">
        {turns.slice(0, 10).map((turn, position) => {
          const turnNumber = position + 1;
          const current = overrides[turn.idx] ?? turn.speaker;
          return (
            <div
              key={turn.idx}
              className="rounded border border-stone-200 bg-stone-50 p-3 text-sm"
            >
              <p className="mb-2 text-stone-900">{turn.text}</p>
              <div className="flex items-center gap-4">
                <label className="inline-flex items-center gap-1.5">
                  <input
                    type="radio"
                    name={`turn-${turn.idx}`}
                    aria-label={`Turn ${turnNumber}: interviewer`}
                    checked={current === "interviewer"}
                    onChange={() => setTurnRole(turn.idx, "interviewer")}
                  />
                  <span>Interviewer</span>
                </label>
                <label className="inline-flex items-center gap-1.5">
                  <input
                    type="radio"
                    name={`turn-${turn.idx}`}
                    aria-label={`Turn ${turnNumber}: interviewee`}
                    checked={current === "interviewee"}
                    onChange={() => setTurnRole(turn.idx, "interviewee")}
                  />
                  <span>Interviewee</span>
                </label>
              </div>
            </div>
          );
        })}
      </div>

      <button
        type="submit"
        className="rounded bg-stone-900 px-4 py-2 text-sm font-medium text-white hover:bg-stone-800"
      >
        Confirm speakers
      </button>
    </form>
  );
}

export default SpeakerCheck;
