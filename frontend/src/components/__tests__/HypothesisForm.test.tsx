import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { HypothesisForm } from "../HypothesisForm";

describe("HypothesisForm", () => {
  it("shows lint suggestions without auto-applying and displays locked badge", async () => {
    const onLint = vi
      .fn()
      .mockResolvedValue([{ kind: "vague_segment", text: "Name a specific segment." }]);
    render(
      <HypothesisForm
        hypothesis={{
          id: 1,
          project_id: 1,
          code: "H1",
          statement: "Bakers waste bread",
          type: "problem",
          k_threshold: 3,
          falsify_text: "None",
          prior_confidence: 70,
          locked_at: "2026-11-18T00:00:00Z",
          version: 2,
          history: [{ version: 1, statement: "Old", k_threshold: 3 }],
        }}
        onSave={vi.fn()}
        onLint={onLint}
      />
    );
    expect(screen.getByText(/Locked — edits are versioned/i)).toBeInTheDocument();
    await userEvent.click(
      screen.getByRole("button", { name: /check my hypothesis/i })
    );
    expect(await screen.findByText(/Name a specific segment/i)).toBeInTheDocument();
  });
});
