"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import type { CostSummary } from "@/lib/api-types";
import { CostMeter } from "./CostMeter";

export interface AppShellProps {
  projectId?: number;
  privacyMode?: "standard" | "sensitive";
  active?: string;
  children: React.ReactNode;
}

const DEFAULT_COST: CostSummary = {
  tokens_in: 0,
  tokens_out: 0,
  calls: 0,
  cache_hits: 0,
  euros: "€0.00",
  by_step: [],
  by_model: [],
  fallbacks: 0,
};

export function AppShell({
  projectId = 1,
  privacyMode = "standard",
  active,
  children,
}: AppShellProps) {
  const [cost, setCost] = useState<CostSummary>(DEFAULT_COST);

  useEffect(() => {
    let mounted = true;
    const load = () => {
      api
        .getCost(projectId)
        .then((res) => {
          if (mounted) setCost(res);
        })
        .catch(() => {
          // ignore offline in unit tests
        });
    };
    load();
    const timer = setInterval(load, 5000);
    return () => {
      mounted = false;
      clearInterval(timer);
    };
  }, [projectId]);

  const navItems = [
    { key: "hypotheses", label: "Hypotheses", href: `/p/${projectId}/hypotheses` },
    { key: "script", label: "Script", href: `/p/${projectId}/script` },
    { key: "interviews", label: "Interviews", href: `/p/${projectId}/interviews` },
    { key: "board", label: "Board", href: `/p/${projectId}/board` },
    { key: "verdict", label: "Verdicts", href: `/p/${projectId}/verdict/2` },
    { key: "decision", label: "Decision", href: `/p/${projectId}/decision` },
    { key: "actions", label: "Actions", href: `/p/${projectId}/actions` },
    { key: "report", label: "Report", href: `/p/${projectId}/report` },
  ];

  return (
    <div className="min-h-screen bg-[#faf8f5] text-[#1c1917]">
      <header className="border-b border-[#e7e2da] bg-[#faf8f5]">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-6 py-4">
          <div className="flex items-center gap-6">
            <Link
              href={`/p/${projectId}/board`}
              className="font-serif text-xl font-bold tracking-tight text-stone-900"
            >
              Verbatim
            </Link>
            <nav aria-label="Project navigation" className="flex flex-wrap gap-2 text-sm">
              {navItems.map((item) => {
                const isCurrent = active === item.key;
                return (
                  <Link
                    key={item.key}
                    href={item.href}
                    aria-current={isCurrent ? "page" : undefined}
                    className={`rounded px-2.5 py-1 transition-colors ${
                      isCurrent
                        ? "bg-stone-900 text-stone-50 font-medium"
                        : "text-stone-700 hover:bg-stone-200/70"
                    }`}
                  >
                    {item.label}
                  </Link>
                );
              })}
            </nav>
          </div>
          <div className="flex items-center gap-3">
            <span className="rounded border border-stone-300 bg-white px-2.5 py-1 text-xs font-medium text-stone-800">
              Privacy: {privacyMode === "sensitive" ? "Sensitive" : "Standard"}
            </span>
            <CostMeter data={cost} />
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-6 py-8">{children}</main>
    </div>
  );
}

export default AppShell;
