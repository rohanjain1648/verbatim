import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { EvidenceCardDto } from "@/lib/api-types";
import { EvidenceCard } from "../EvidenceCard";

function card(overrides: Partial<EvidenceCardDto> = {}): EvidenceCardDto {
  return {
    id: 1,
    interview_id: 1,
    interview_pseudonym: "Baker A",
    turn_ids: [1],
    char_span: [0, 10],
    start_s: 12.5,
    quote: "we bin 40 baguettes",
    hypothesis_id: 1,
    hypothesis_code: "H1",
    stance: "supports",
    level: 4,
    kinds: ["behaviour"],
    rationale: "r",
    confidence: 0.9,
    model: "m",
    prompt_version: "1",
    second_opinion: null,
    needs_eye: false,
    founder_status: "pending",
    founder_reason: null,
    founder_hypothesis_id: null,
    founder_stance: null,
    founder_level: null,
    translation_en: null,
    ...overrides,
  };
}

describe("EvidenceCard", () => {
  it("shows stance as text not only colour", () => {
    render(<EvidenceCard card={card({ stance: "contradicts" })} />);
    expect(screen.getByText(/contradicts/i)).toBeInTheDocument();
  });

  it("shows both grades when edited", () => {
    render(
      <EvidenceCard
        card={card({ level: 4, founder_level: 2, founder_status: "edited" })}
      />
    );
    expect(screen.getByText("Model: L4 · You: L2")).toBeInTheDocument();
  });
});
