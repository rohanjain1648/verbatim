"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import AppShell from "@/components/AppShell";
import TripwireEditor from "@/components/TripwireEditor";
import { api } from "@/lib/api";
import type { DecisionDto, HypothesisDto, TripwireDto } from "@/lib/api-types";
import { useScreenTelemetry } from "@/lib/telemetry";

export default function DecisionPage() {
  const params = useParams<{ pid: string }>();
  const pid = Number(params?.pid || 1);
  useScreenTelemetry(pid, "decision");

  const [hypotheses, setHypotheses] = useState<HypothesisDto[]>([]);
  const [decision, setDecision] = useState<DecisionDto | null>(null);
  const [choice, setChoice] = useState<
    "persevere" | "pivot" | "test_more" | "kill"
  >("test_more");
  const [rationale, setRationale] = useState("");
  const [tripwires, setTripwires] = useState<TripwireDto[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [plan, setPlan] = useState<{
    who: string[];
    questions: string[];
    rationale: string;
    drafts: number;
  } | null>(null);
  const [planning, setPlanning] = useState(false);

  const handlePlan = async () => {
    setError(null);
    setPlanning(true);
    try {
      const res = await api.startNextSteps(pid);
      const p = res.plan ?? { who: [], questions: [], rationale: "" };
      setPlan({ who: p.who ?? [], questions: p.questions ?? [], rationale: p.rationale ?? "", drafts: res.actions.length });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setPlanning(false);
    }
  };

  useEffect(() => {
    api
      .listHypotheses(pid)
      .then(setHypotheses)
      .catch(() => {});
    api
      .getDecision(pid)
      .then((d) => {
        if (d) {
          setDecision(d);
          setChoice(d.choice);
          setRationale(d.rationale);
          setTripwires(d.tripwires);
        }
      })
      .catch(() => {});
  }, [pid]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const saved = await api.saveDecision(pid, {
        choice,
        rationale,
        tripwires,
      });
      setDecision(saved);
    } catch (err) {
      setError((err as Error).message);
    }
  };

  return (
    <AppShell projectId={pid} active="decision">
      <div className="max-w-3xl space-y-6">
        <h1 className="font-serif text-2xl font-bold text-stone-900">
          Decision &amp; Tripwires
        </h1>

        {decision?.status === "reopened" && (
          <div
            role="alert"
            className="rounded border border-amber-700 bg-amber-50 p-4 text-sm font-medium text-amber-950"
          >
            Reopened by new evidence — a tripwire was triggered
            {decision.tripwires
              .filter((t) => t.status === "triggered" && t.triggered_by)
              .map((t) => (
                <span key={`${t.hypothesis_id}-${t.triggered_by}`}>
                  {" "}by card{" "}
                  <Link href={`/p/${pid}/board`} className="underline">
                    [C{t.triggered_by}]
                  </Link>{" "}
                  ({t.hypothesis_code ?? `H${t.hypothesis_id}`}: {t.text})
                </span>
              ))}
            .
          </div>
        )}

        <form
          onSubmit={handleSave}
          className="space-y-4 rounded-card border border-stone-300/80 bg-white shadow-soft p-6"
        >
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium text-stone-800">
              Your decision
            </legend>
            <div className="grid gap-2 sm:grid-cols-4">
              {(["persevere", "pivot", "test_more", "kill"] as const).map(
                (c) => (
                  <label
                    key={c}
                    className="flex items-center gap-2 rounded border border-stone-200 bg-stone-50 px-3 py-2 text-sm font-medium text-stone-900"
                  >
                    <input
                      type="radio"
                      name="choice"
                      value={c}
                      checked={choice === c}
                      onChange={() => setChoice(c)}
                    />
                    <span>{c}</span>
                  </label>
                )
              )}
            </div>
          </fieldset>

          <label className="block text-sm font-medium text-stone-800">
            Why are you making this call?
            <textarea
              rows={3}
              required
              value={rationale}
              onChange={(e) => setRationale(e.target.value)}
              className="mt-1 w-full rounded border border-stone-300 p-2.5 text-sm"
            />
          </label>

          <TripwireEditor
            hypotheses={hypotheses}
            value={tripwires}
            onChange={setTripwires}
          />

          {error && (
            <p role="alert" className="text-sm text-red-700">
              {error}
            </p>
          )}

          <div className="flex flex-wrap gap-3">
            <button
              type="submit"
              className="rounded bg-stone-900 px-4 py-2 text-sm font-medium text-white hover:bg-stone-800"
            >
              Save decision
            </button>
            <button
              type="button"
              onClick={handlePlan}
              disabled={planning}
              className="rounded border border-stone-300 bg-white px-4 py-2 text-sm font-medium text-stone-900 hover:bg-stone-100 disabled:opacity-50"
            >
              {planning ? "Planning…" : "Plan next steps"}
            </button>
          </div>
        </form>

        {plan && (
          <section
            aria-label="Next interview plan"
            className="space-y-3 rounded-card border border-stone-300/80 bg-white shadow-soft p-6 text-sm text-stone-900"
          >
            <h2 className="font-serif text-xl font-bold">Next interviews</h2>
            <p className="text-stone-700">{plan.rationale}</p>
            {plan.who.length > 0 && (
              <div>
                <h3 className="font-semibold">Who to talk to</h3>
                <ul className="list-disc pl-5">
                  {plan.who.map((w, i) => (
                    <li key={i}>{w}</li>
                  ))}
                </ul>
              </div>
            )}
            {plan.questions.length > 0 && (
              <div>
                <h3 className="font-semibold">Questions to ask</h3>
                <ul className="list-disc pl-5">
                  {plan.questions.map((q, i) => (
                    <li key={i}>{q}</li>
                  ))}
                </ul>
              </div>
            )}
            <p>
              {plan.drafts} follow-up draft(s) are waiting for you in the{" "}
              <Link href={`/p/${pid}/actions`} className="font-medium underline">
                Approval Queue
              </Link>
              .
            </p>
          </section>
        )}
      </div>
    </AppShell>
  );
}
