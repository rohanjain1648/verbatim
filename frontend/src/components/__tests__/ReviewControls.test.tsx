import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ReviewControls } from "../ReviewControls";

describe("ReviewControls", () => {
  it("reject disabled without reason", () => {
    render(<ReviewControls cardId={1} />);
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    expect(screen.getByRole("button", { name: "Confirm reject" })).toBeDisabled();
  });
});
