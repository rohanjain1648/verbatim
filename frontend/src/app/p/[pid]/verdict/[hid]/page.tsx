"use client";

import React, { useEffect, useRef, useState } from "react";
import { useParams } from "next/navigation";
import AppShell from "@/components/AppShell";
import BiasMirror from "@/components/BiasMirror";
import BlindCall, { VERDICT_OPTIONS } from "@/components/BlindCall";
import Reveal from "@/components/Reveal";
import Steelman from "@/components/Steelman";
import { api } from "@/lib/api";
import type { RoundDto, VerdictLabel } from "@/lib/api-types";
import { useScreenTelemetry } from "@/lib/telemetry";

export default function VerdictPage() {
  const params = useParams<{ pid: string; hid: string }>();
  const pid = Number(params?.pid || 1);
  const hid = Number(params?.hid || 2);
  useScreenTelemetry(pid, "verdict");

  const [round, setRound] = useState<RoundDto | null>(null);
  const [finalVerdict, setFinalVerdict] = useState<VerdictLabel>("Supported");
  const [finalConfidence, setFinalConfidence] = useState<number>(70);
  const [steelmanResponse, setSteelmanResponse] = useState<string>("");
  const [error, setError] = useState<string | null>(null);

  // Resume the open round if there is one; a finished round stays on screen until the founder
  // asks for a new one. (Creating a round on every visit would leave a trail of empty rounds.)
  const loadRound = async (startNew: boolean) => {
    setError(null);
    try {
      const rounds = await api.listRounds(hid);
      const latest = rounds[rounds.length - 1];
      const id =
        !startNew && latest ? latest.id : (await api.startRound(hid)).round_id;
      const full = await api.getRound(id);
      setRound(full);
      if (full.founder_final) {
        setFinalVerdict(full.founder_final.verdict);
        setFinalConfidence(full.founder_final.confidence);
      } else if (full.founder_blind) {
        setFinalVerdict(full.founder_blind.verdict);
        setFinalConfidence(full.founder_blind.confidence);
      }
      setSteelmanResponse(full.founder_response ?? "");
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const started = useRef<number | null>(null);
  useEffect(() => {
    if (started.current === hid) return; // React StrictMode runs effects twice in dev
    started.current = hid;
    loadRound(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hid]);

  const handleLockBlind = async (verdict: VerdictLabel, confidence: number) => {
    setError(null);
    if (!round) return;
    try {
      const updated = await api.submitBlind(round.id, verdict, confidence);
      setRound(updated);
      setFinalVerdict(verdict);
      setFinalConfidence(confidence);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const handleSaveFinal = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!round) return;
    try {
      const updated = await api.submitFinal(
        round.id,
        finalVerdict,
        finalConfidence,
        steelmanResponse
      );
      setRound(updated);
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const isRevealed =
    round && (round.status === "revealed" || round.status === "final");

  return (
    <AppShell projectId={pid} active="verdict">
      <div className="mx-auto max-w-3xl space-y-6">
        <h1 className="font-serif text-2xl font-bold text-stone-900">
          Verdict Checkpoint — {round?.hypothesis_code ?? `H${hid}`}
        </h1>

        {round && round.status === "awaiting_blind" && (
          <BlindCall onLock={handleLockBlind} />
        )}

        {!round && error && (
          <p role="alert" className="text-sm font-medium text-red-700">
            {error}
          </p>
        )}

        {round?.status === "final" && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded border border-stone-300 bg-stone-50 p-4 text-sm text-stone-900">
            <span>
              Round {round.round_no} is final: you called it{" "}
              <strong>{round.founder_final?.verdict}</strong> ({round.founder_final?.confidence}%).
            </span>
            <button
              type="button"
              onClick={() => loadRound(true)}
              className="rounded border border-stone-400 bg-white px-3 py-1.5 text-xs font-medium text-stone-900 hover:bg-stone-100"
            >
              Start a new blind round
            </button>
          </div>
        )}

        {isRevealed && round.agent && (
          <>
            <Reveal
              agent={round.agent}
              withEdits={round.with_edits}
              narrative={round.narrative ?? ""}
            />

            <BiasMirror notes={round.bias_notes ?? []} />

            <Steelman
              text={round.steelman?.text ?? ""}
              citedCardIds={round.steelman?.cited_card_ids ?? []}
              response={steelmanResponse}
              onResponseChange={setSteelmanResponse}
              required={finalVerdict === "Supported"}
            />

            <form
              onSubmit={handleSaveFinal}
              className="space-y-4 rounded-card border border-stone-300/80 bg-white shadow-soft p-6"
            >
              <h2 className="font-serif text-xl font-bold text-stone-900">
                3. Your Final Verdict
              </h2>
              <fieldset className="space-y-2">
                <legend className="text-sm font-medium text-stone-800">
                  Final verdict choice
                </legend>
                <div className="grid gap-2 sm:grid-cols-2">
                  {VERDICT_OPTIONS.map((option) => (
                    <label
                      key={option}
                      className="flex items-center gap-2 rounded border border-stone-200 bg-stone-50 px-3 py-2 text-sm font-medium text-stone-900"
                    >
                      <input
                        type="radio"
                        name="final_verdict"
                        value={option}
                        checked={finalVerdict === option}
                        onChange={() => setFinalVerdict(option)}
                      />
                      <span>{option}</span>
                    </label>
                  ))}
                </div>
              </fieldset>

              <label className="block text-sm font-medium text-stone-800">
                Final confidence: {finalConfidence}%
                <input
                  type="range"
                  min={0}
                  max={100}
                  value={finalConfidence}
                  onChange={(e) => setFinalConfidence(Number(e.target.value))}
                  aria-label="Final confidence"
                  className="mt-2 w-full"
                />
              </label>

              {error && (
                <p role="alert" className="text-sm font-medium text-red-700">
                  {error}
                </p>
              )}

              <button
                type="submit"
                disabled={round.status === "final"}
                className="rounded bg-stone-900 px-4 py-2 text-sm font-medium text-white hover:bg-stone-800 disabled:cursor-not-allowed disabled:opacity-50"
              >
                Save final verdict
              </button>
            </form>
          </>
        )}
      </div>
    </AppShell>
  );
}
