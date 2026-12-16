import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { HypothesisDto } from "@/lib/api-types";
import { TripwireEditor } from "../TripwireEditor";

const HYPS: HypothesisDto[] = [
  {
    id: 1,
    project_id: 1,
    code: "H1",
    statement: "Bakers waste bread",
    type: "problem",
    k_threshold: 3,
    falsify_text: "f",
    prior_confidence: 70,
    locked_at: null,
    version: 1,
    history: [],
  },
];

describe("TripwireEditor", () => {
  it("max three tripwires", async () => {
    render(<TripwireEditor hypotheses={HYPS} />);
    for (let i = 0; i < 3; i++) {
      await userEvent.click(
        screen.getByRole("button", { name: /add tripwire/i })
      );
    }
    expect(
      screen.getByRole("button", { name: /add tripwire/i })
    ).toBeDisabled();
  });
});
