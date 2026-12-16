import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { CostMeter } from "../CostMeter";

describe("CostMeter", () => {
  it("always shows €0.00 and token totals", async () => {
    render(
      <CostMeter
        data={{
          tokens_in: 30000,
          tokens_out: 8000,
          calls: 24,
          cache_hits: 5,
          euros: "€0.00",
          by_step: [],
          by_model: [],
          fallbacks: 0,
        }}
      />
    );
    expect(screen.getByText("€0.00")).toBeInTheDocument();
    expect(screen.getByText(/38,000 tokens/)).toBeInTheDocument();
  });
});
