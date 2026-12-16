import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { SpeakerCheck } from "../SpeakerCheck";

function turn(idx: number, speaker: "interviewer" | "interviewee" | "unknown") {
  return { idx, speaker, text: `Turn ${idx} text` };
}

describe("SpeakerCheck", () => {
  it("speaker check posts overrides", async () => {
    const post = vi.fn();
    render(
      <SpeakerCheck
        interviewId={7}
        turns={[turn(0, "unknown"), turn(1, "unknown")]}
        rawSpeakers={[]}
        onConfirm={post}
      />
    );
    await userEvent.click(
      screen.getByRole("radio", { name: "Turn 1: interviewer" })
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Confirm speakers" })
    );
    expect(post).toHaveBeenCalledWith({ overrides: { 0: "interviewer" } });
  });
});
