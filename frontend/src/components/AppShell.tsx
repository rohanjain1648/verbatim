"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { API_BASE, api } from "@/lib/api";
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
  const [apiDown, setApiDown] = useState(false);

  useEffect(() => {
    let mounted = true;
    const load = () => {
      api
        .getCost(projectId)
        .then((res) => {
          if (!mounted) return;
          setCost(res);
          setApiDown(false);
        })
        .catch(() => {
          if (mounted) setApiDown(true);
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
    <div className="min-h-screen bg-ivory text-ink">
      <header className="z-40 md:sticky md:top-0 border-b border-stone-300/70 bg-ivory/90 backdrop-blur-md">
        <div className="mx-auto flex max-w-[1240px] flex-wrap items-center justify-between gap-x-6 gap-y-3 px-6 py-3.5">
          <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
            <Link
              href="/"
              className="flex items-baseline gap-1.5 font-serif text-[1.35rem] font-semibold tracking-tight text-stone-900"
            >
              <span aria-hidden="true" className="font-quote text-2xl leading-none text-amber-500">
                “
              </span>
              Verbatim
            </Link>
            <nav aria-label="Project navigation" className="flex flex-wrap gap-1 text-sm">
              {navItems.map((item) => {
                const isCurrent = active === item.key;
                return (
                  <Link
                    key={item.key}
                    href={item.href}
                    aria-current={isCurrent ? "page" : undefined}
                    className={`rounded-full px-2.5 py-1.5 transition-colors duration-300 ease-calm ${
                      isCurrent
                        ? "bg-stone-900 font-medium text-stone-50"
                        : "text-stone-700 hover:bg-stone-900/[.06] hover:text-stone-900"
                    }`}
                  >
                    {item.label}
                  </Link>
                );
              })}
            </nav>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-stone-300 bg-white/70 px-3 py-1 text-xs font-medium text-stone-700">
              <span
                aria-hidden="true"
                className={`h-1.5 w-1.5 rounded-full ${
                  privacyMode === "sensitive" ? "bg-amber-500" : "bg-emerald-500"
                }`}
              />
              {privacyMode === "sensitive" ? "Sensitive privacy" : "Standard privacy"}
            </span>
            <CostMeter data={cost} />
          </div>
        </div>
      </header>
      {apiDown && (
        <div role="status" className="border-b border-amber-200 bg-amber-50">
          <p className="mx-auto max-w-[1240px] px-6 py-2.5 text-sm text-amber-950">
            Can&apos;t reach the Verbatim API at {API_BASE}. A free hosted backend sleeps when idle
            and can take a minute to wake up; this page retries every few seconds.
          </p>
        </div>
      )}
      <main className="mx-auto max-w-[1240px] px-6 py-10">{children}</main>
    </div>
  );
}

export default AppShell;
