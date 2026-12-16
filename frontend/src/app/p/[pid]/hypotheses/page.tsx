"use client";

import React, { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import AppShell from "@/components/AppShell";
import HypothesisForm from "@/components/HypothesisForm";
import { api } from "@/lib/api";
import type { HypothesisDto } from "@/lib/api-types";
import { useScreenTelemetry } from "@/lib/telemetry";

export default function HypothesesPage() {
  const params = useParams<{ pid: string }>();
  const pid = Number(params?.pid || 1);
  useScreenTelemetry(pid, "hypotheses");

  const [hypotheses, setHypotheses] = useState<HypothesisDto[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .listHypotheses(pid)
      .then(setHypotheses)
      .catch(() => {});
  }, [pid]);

  return (
    <AppShell projectId={pid} active="hypotheses">
      <div className="space-y-6">
        <h1 className="font-serif text-2xl font-bold text-stone-900">
          Pre-registered Hypotheses
        </h1>
        {error && (
          <p role="alert" className="text-sm text-red-700">
            {error}
          </p>
        )}
        <div className="space-y-4">
          {hypotheses.map((h) => (
            <div key={h.id} className="space-y-2">
              <h2 className="font-serif text-lg font-semibold text-stone-900">
                {h.code}: {h.statement}
              </h2>
              <HypothesisForm
                hypothesis={h}
                onSave={(data) => {
                  api
                    .patchHypothesis(h.id, data)
                    .then((updated) =>
                      setHypotheses((prev) =>
                        prev.map((x) => (x.id === h.id ? updated : x))
                      )
                    )
                    .catch((e) => setError(e.message));
                }}
                onLint={async () => {
                  const res = await api.lintHypothesis(h.id);
                  return res.suggestions;
                }}
              />
            </div>
          ))}
        </div>
      </div>
    </AppShell>
  );
}
