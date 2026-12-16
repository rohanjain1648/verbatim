/**
 * Screen-level thinking-time telemetry hook (Task 26).
 * Posts `enter` on mount and `leave` on unmount or `visibilitychange`.
 */

"use client";

import { useEffect } from "react";
import { apiFetch } from "./api";

export type ScreenName =
  | "hypotheses"
  | "script"
  | "interviews"
  | "board"
  | "verdict"
  | "decision"
  | "actions"
  | "report";

function postTelemetry(projectId: number, screen: ScreenName, event: "enter" | "leave") {
  apiFetch("/api/telemetry", {
    method: "POST",
    body: JSON.stringify({
      project_id: projectId,
      screen,
      event,
      at: Date.now() / 1000,
    }),
  }).catch(() => {
    // non-blocking telemetry
  });
}

export function useScreenTelemetry(projectId: number, screen: ScreenName): void {
  useEffect(() => {
    if (!projectId) return;
    postTelemetry(projectId, screen, "enter");

    const onVisibility = () => {
      if (document.visibilityState === "hidden") {
        postTelemetry(projectId, screen, "leave");
      } else if (document.visibilityState === "visible") {
        postTelemetry(projectId, screen, "enter");
      }
    };
    document.addEventListener("visibilitychange", onVisibility);

    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      postTelemetry(projectId, screen, "leave");
    };
  }, [projectId, screen]);
}
