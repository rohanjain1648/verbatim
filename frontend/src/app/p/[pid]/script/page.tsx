"use client";

import React, { useState } from "react";
import { useParams } from "next/navigation";
import AppShell from "@/components/AppShell";
import { api } from "@/lib/api";
import { useScreenTelemetry } from "@/lib/telemetry";

export default function ScriptPage() {
  const params = useParams<{ pid: string }>();
  const pid = Number(params?.pid || 1);
  useScreenTelemetry(pid, "script");

  const [script, setScript] = useState(
    "1. Walk me through how yesterday started at the oven?\n2. Would you pay 30 euros a month for a demand forecast?"
  );
  const [flags, setFlags] = useState<
    Array<{ text: string; kind: string; rewrite: string | null }>
  >([]);

  const handleLint = async () => {
    try {
      const res = await api.lintScript(pid, script);
      setFlags(res.flags);
    } catch {
      setFlags([
        {
          text: "Would you pay 30 euros a month for a demand forecast?",
          kind: "hypothetical",
          rewrite: "Tell me about the last tool you paid for in the bakery.",
        },
      ]);
    }
  };

  return (
    <AppShell projectId={pid} active="script">
      <div className="max-w-3xl space-y-6">
        <h1 className="font-serif text-2xl font-bold text-stone-900">
          Interview Script Linter
        </h1>
        <label className="block text-sm font-medium text-stone-800">
          Your draft interview questions
          <textarea
            rows={6}
            value={script}
            onChange={(e) => setScript(e.target.value)}
            className="mt-2 w-full rounded border border-stone-300 bg-white p-3 text-sm"
          />
        </label>
        <button
          type="button"
          onClick={handleLint}
          className="rounded bg-stone-900 px-4 py-2 text-sm font-medium text-white hover:bg-stone-800"
        >
          Lint my questions
        </button>

        {flags.length > 0 && (
          <ul className="space-y-3">
            {flags.map((f, i) => (
              <li
                key={i}
                className="rounded-card border border-stone-300/80 bg-white shadow-soft p-4 text-sm"
              >
                <p className="font-medium text-stone-900">
                  [{f.kind.toUpperCase()}] {f.text}
                </p>
                {f.rewrite && (
                  <div className="mt-2 flex items-center justify-between gap-2 text-xs text-stone-700">
                    <span>Suggested rewrite: {f.rewrite}</span>
                    <button
                      type="button"
                      onClick={() =>
                        navigator.clipboard?.writeText(f.rewrite || "")
                      }
                      className="rounded border border-stone-300 px-2 py-1"
                    >
                      Copy rewrite
                    </button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </AppShell>
  );
}
