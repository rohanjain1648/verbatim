"use client";

import React, { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import AppShell from "@/components/AppShell";
import LanguageBank, { type LanguageBankEntry } from "@/components/LanguageBank";
import { api } from "@/lib/api";
import { useScreenTelemetry } from "@/lib/telemetry";

export default function ReportPage() {
  const params = useParams<{ pid: string }>();
  const pid = Number(params?.pid || 1);
  useScreenTelemetry(pid, "report");

  const [markdown, setMarkdown] = useState<string>("");
  const [bank, setBank] = useState<LanguageBankEntry[]>([]);
  const [shareMessage, setShareMessage] = useState<string | null>(null);

  useEffect(() => {
    api
      .getReport(pid)
      .then((r) => {
        setMarkdown(r.markdown);
        setBank(r.language_bank);
      })
      .catch(() => {});
  }, [pid]);

  const handleShare = async () => {
    try {
      const action = await api.createShare(pid);
      setShareMessage(
        `Queued share action #${action.id} (${action.status}). Approve it in the Approval Queue after the PII check.`
      );
    } catch (e) {
      setShareMessage((e as Error).message);
    }
  };

  return (
    <AppShell projectId={pid} active="report">
      <div className="max-w-3xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <h1 className="font-serif text-2xl font-bold text-stone-900">
            Evidence Report &amp; Language Bank
          </h1>
          <button
            type="button"
            onClick={handleShare}
            className="rounded bg-stone-900 px-4 py-2 text-sm font-medium text-white hover:bg-stone-800"
          >
            Share report
          </button>
        </div>

        {shareMessage && (
          <p role="status" className="text-sm text-stone-800">
            {shareMessage}
          </p>
        )}

        <pre className="whitespace-pre-wrap rounded-card border border-stone-300/80 bg-white shadow-soft p-5 font-sans text-sm leading-relaxed text-stone-900">
          {markdown || "Loading evidence report..."}
        </pre>

        <LanguageBank entries={bank} />
      </div>
    </AppShell>
  );
}
