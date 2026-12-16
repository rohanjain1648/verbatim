"use client";

import React from "react";
import type { CostSummary } from "@/lib/api-types";

export interface CostMeterProps {
  data: CostSummary;
}

export function CostMeter({ data }: CostMeterProps) {
  const totalTokens = (data.tokens_in || 0) + (data.tokens_out || 0);
  const formattedTokens = totalTokens.toLocaleString("en-US");

  return (
    <div
      className="inline-flex items-center gap-3 rounded border border-stone-300 bg-stone-100 px-3 py-1 text-xs font-medium text-stone-800 tabular-nums"
      aria-label="Frugality and token cost meter"
    >
      <span className="font-semibold text-stone-900">€0.00</span>
      <span aria-hidden="true">·</span>
      <span>{formattedTokens} tokens</span>
      <span aria-hidden="true">·</span>
      <span>
        {data.calls} calls ({data.cache_hits} cached)
      </span>
    </div>
  );
}
export default CostMeter;
