"use client";

import React, { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import ActionQueue from "@/components/ActionQueue";
import AppShell from "@/components/AppShell";
import { api } from "@/lib/api";
import type { ActionDto } from "@/lib/api-types";
import { useScreenTelemetry } from "@/lib/telemetry";

export default function ActionsPage() {
  const params = useParams<{ pid: string }>();
  const pid = Number(params?.pid || 1);
  useScreenTelemetry(pid, "actions");

  const [actions, setActions] = useState<ActionDto[]>([]);

  useEffect(() => {
    api
      .listActions(pid)
      .then(setActions)
      .catch(() => {});
  }, [pid]);

  return (
    <AppShell projectId={pid} active="actions">
      <div className="max-w-3xl space-y-6">
        <h1 className="font-serif text-2xl font-bold text-stone-900">
          Approval Queue
        </h1>
        <ActionQueue
          actions={actions}
          onApprove={(id) =>
            api.approveAction(id).then((updated) =>
              setActions((prev) =>
                prev.map((a) => (a.id === id ? updated : a))
              )
            )
          }
          onReject={(id) =>
            api.rejectAction(id).then((updated) =>
              setActions((prev) =>
                prev.map((a) => (a.id === id ? updated : a))
              )
            )
          }
        />
      </div>
    </AppShell>
  );
}
