import { describe, expect, it } from "vitest";
import { getByoKey, getSessionId, setByoKey } from "../session";

describe("session", () => {
  it("session id is stable across calls", () => {
    expect(getSessionId()).toBe(getSessionId());
  });

  it("stores and clears a BYO Groq key locally", () => {
    setByoKey("gsk_local_only");
    expect(getByoKey()).toBe("gsk_local_only");
    setByoKey(null);
    expect(getByoKey()).toBeNull();
  });
});
