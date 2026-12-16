import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ConsentGate } from "../ConsentGate";

describe("ConsentGate", () => {
  it("blocks submit until consent ticked", async () => {
    render(<ConsentGate onSubmit={vi.fn()} />);
    expect(screen.getByRole("button", { name: /add interview/i })).toBeDisabled();
    await userEvent.click(
      screen.getByLabelText(/agreed to be recorded and analysed/i)
    );
    expect(screen.getByRole("button", { name: /add interview/i })).toBeEnabled();
  });
});
