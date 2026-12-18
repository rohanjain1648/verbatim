"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import AppShell from "@/components/AppShell";
import ChallengeDialog from "@/components/ChallengeDialog";
import EvidenceCard from "@/components/EvidenceCard";
import ReviewControls from "@/components/ReviewControls";
import TranscriptDrawer from "@/components/TranscriptDrawer";
import { api } from "@/lib/api";
import type { EvidenceCardDto, HypothesisDto } from "@/lib/api-types";
import { useScreenTelemetry } from "@/lib/telemetry";

export default function BoardPage() {
  const params = useParams<{ pid: string }>();
  const pid = Number(params?.pid || 1);
  useScreenTelemetry(pid, "board");

  const [hypotheses, setHypotheses] = useState<HypothesisDto[]>([]);
  const [cards, setCards] = useState<EvidenceCardDto[]>([]);
  const [drawerCard, setDrawerCard] = useState<EvidenceCardDto | null>(null);

  useEffect(() => {
    api
      .listHypotheses(pid)
      .then(setHypotheses)
      .catch(() => {});
    api
      .getBoard(pid)
      .then(setCards)
      .catch(() => {});
  }, [pid]);

  const handleReview = async (
    cardId: number,
    payload: {
      action: "accept" | "reject" | "retag";
      reason?: string;
      level?: number;
      stance?: string;
    }
  ) => {
    const updated = await api.reviewCard(cardId, payload);
    setCards((prev) => prev.map((c) => (c.id === cardId ? updated : c)));
  };

  return (
    <AppShell projectId={pid} active="board">
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <h1 className="font-serif text-2xl font-bold text-stone-900">
            Evidence Board (Deciding First)
          </h1>
        </div>

        <div className="grid gap-6 md:grid-cols-3">
          {hypotheses.map((h) => {
            const colCards = cards.filter((c) => c.hypothesis_id === h.id);
            return (
              <section key={h.id} className="space-y-3">
                <div className="flex items-center justify-between rounded-card border border-stone-300/80 bg-white shadow-soft p-3">
                  <div>
                    <h2 className="font-serif text-base font-bold text-stone-900">
                      {h.code}: {h.statement}
                    </h2>
                    {h.new_evidence && (
                      <span className="mt-1 inline-block rounded bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-900">
                        New evidence
                      </span>
                    )}
                  </div>
                  <Link
                    href={`/p/${pid}/verdict/${h.id}`}
                    className="rounded border border-stone-400 px-2.5 py-1 text-xs font-medium text-stone-900 hover:bg-stone-100"
                  >
                    Start a new blind round
                  </Link>
                </div>

                <div className="space-y-3">
                  {colCards.map((card) => (
                    <EvidenceCard
                      key={card.id}
                      card={card}
                      onTranslate={(id) => api.translateCard(id)}
                      onOpenTranscript={(c) => setDrawerCard(c)}
                    >
                      <ReviewControls cardId={card.id} onReview={handleReview} />
                      <ChallengeDialog
                        cardId={card.id}
                        onChallenge={async (id, text) => {
                          const res = await api.challengeCard(id, text);
                          setCards((prev) =>
                            prev.map((c) => (c.id === id ? res.card : c))
                          );
                          return { outcome: res.outcome, text: res.text };
                        }}
                      />
                    </EvidenceCard>
                  ))}
                </div>
              </section>
            );
          })}
        </div>

        <TranscriptDrawer card={drawerCard} onClose={() => setDrawerCard(null)} />
      </div>
    </AppShell>
  );
}
