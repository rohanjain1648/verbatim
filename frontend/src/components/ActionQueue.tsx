"use client";

import React, { useState } from "react";
import { exportAction, type ExportFormat } from "@/lib/api";
import type { ActionDto } from "@/lib/api-types";

export interface ActionQueueProps {
  actions: ActionDto[];
  onApprove?: (id: number) => void;
  onReject?: (id: number) => void;
}

export function ActionQueue({
  actions,
  onApprove,
  onReject,
}: ActionQueueProps) {
  const [exportError, setExportError] = useState<string | null>(null);
  const runExport = (id: number, format: ExportFormat) => {
    setExportError(null);
    exportAction(id, format).catch((e: Error) => setExportError(e.message));
  };
  return (
    <div className="space-y-4">
      <div
        role="note"
        className="rounded border border-stone-300 bg-amber-50 px-4 py-3 text-sm font-medium text-stone-900"
      >
        Verbatim never sends anything. Approved drafts are exported for you to
        send.
      </div>

      {exportError && (
        <p role="alert" className="text-sm font-medium text-red-700">
          {exportError}
        </p>
      )}

      {actions.length === 0 && (
        <p className="text-sm text-stone-700">
          Nothing to approve yet. Plan next steps on the Decision page, or share the report.
        </p>
      )}

      {actions.map((action) => {
        const isApproved =
          action.status === "approved" || action.status === "exported";
        return (
          <article
            key={action.id}
            className="space-y-3 rounded-card border border-stone-300/80 bg-white shadow-soft p-5"
          >
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold uppercase text-stone-700">
                {action.kind}
              </span>
              <span className="rounded bg-stone-100 px-2 py-0.5 font-medium text-stone-800">
                {action.status}
              </span>
            </div>

            {action.payload.subject && (
              <p className="text-sm font-semibold text-stone-900">
                Subject: {action.payload.subject}
              </p>
            )}
            {action.payload.body && (
              <pre className="whitespace-pre-wrap rounded bg-stone-50 p-3 font-sans text-xs text-stone-800">
                {action.payload.body}
              </pre>
            )}

            <div className="flex flex-wrap gap-2 pt-1 text-xs">
              <button
                type="button"
                onClick={() => onApprove?.(action.id)}
                className="rounded bg-stone-900 px-3 py-1.5 font-medium text-white hover:bg-stone-800"
              >
                Approve
              </button>
              <button
                type="button"
                onClick={() => onReject?.(action.id)}
                className="rounded border border-stone-300 bg-white px-3 py-1.5 font-medium text-stone-800 hover:bg-stone-100"
              >
                Reject
              </button>
              {(action.kind === "share_report"
                ? ([["md", "Export .md"], ["html", "Export .html"]] as const)
                : ([["eml", "Export .eml"], ["mailto", "Open mailto"]] as const)
              ).map(([format, label]) => (
                <button
                  key={format}
                  type="button"
                  disabled={!isApproved}
                  onClick={() => runExport(action.id, format)}
                  className="rounded border border-stone-300 bg-white px-3 py-1.5 font-medium text-stone-900 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {label}
                </button>
              ))}
            </div>
          </article>
        );
      })}
    </div>
  );
}

export default ActionQueue;
