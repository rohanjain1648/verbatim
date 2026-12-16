import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ActionDto } from "@/lib/api-types";
import { ActionQueue } from "../ActionQueue";

function action(overrides: Partial<ActionDto> = {}): ActionDto {
  return {
    id: 1,
    kind: "email_draft",
    status: "pending",
    decided_at: null,
    payload: { subject: "Thanks", body: "Hi there" },
    ...overrides,
  };
}

describe("ActionQueue", () => {
  it("export disabled until approved", () => {
    render(<ActionQueue actions={[action({ status: "pending" })]} />);
    expect(screen.getByRole("button", { name: /export .eml/i })).toBeDisabled();
  });
});
