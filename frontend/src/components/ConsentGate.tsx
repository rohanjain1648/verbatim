"use client";

import React, { useState } from "react";

export interface ConsentGateProps {
  onSubmit: (payload: {
    pseudonym: string;
    segment: string;
    relationship: string;
    language: string;
    consent: boolean;
  }) => void;
  /** The transcript inputs (file or paste), shown inside the gated form. */
  children?: React.ReactNode;
  /** Keeps "Add interview" disabled for reasons besides consent (no file yet, busy). */
  submitDisabled?: boolean;
}

const CONSENT_LINE =
  "Before we start: is it okay if I record and analyse our conversation for our product research? You can ask me to delete it at any time.";

export function ConsentGate({ onSubmit, children, submitDisabled }: ConsentGateProps) {
  const [pseudonym, setPseudonym] = useState("Baker I");
  const [segment, setSegment] = useState("independent");
  const [relationship, setRelationship] = useState("stranger");
  const [language, setLanguage] = useState("en");
  const [consented, setConsented] = useState(false);
  const [copied, setCopied] = useState(false);

  const handleCopy = () => {
    if (typeof navigator !== "undefined" && navigator.clipboard) {
      navigator.clipboard.writeText(CONSENT_LINE).catch(() => {});
    }
    setCopied(true);
  };

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (!consented || submitDisabled) return;
        onSubmit({ pseudonym, segment, relationship, language, consent: consented });
      }}
      className="space-y-4 rounded-card border border-stone-300/80 bg-white shadow-soft p-5"
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="block text-sm font-medium text-stone-800">
          Pseudonym
          <input
            type="text"
            value={pseudonym}
            onChange={(e) => setPseudonym(e.target.value)}
            className="mt-1 w-full rounded border border-stone-300 px-3 py-1.5 text-sm"
          />
        </label>
        <label className="block text-sm font-medium text-stone-800">
          Segment
          <input
            type="text"
            value={segment}
            onChange={(e) => setSegment(e.target.value)}
            className="mt-1 w-full rounded border border-stone-300 px-3 py-1.5 text-sm"
          />
        </label>
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <label className="block text-sm font-medium text-stone-800">
          Relationship
          <select
            value={relationship}
            onChange={(e) => setRelationship(e.target.value)}
            className="mt-1 w-full rounded border border-stone-300 bg-white px-3 py-1.5 text-sm"
          >
            <option value="stranger">Stranger</option>
            <option value="warm_intro">Warm intro</option>
            <option value="friend_family">Friend / family</option>
          </select>
        </label>
        <label className="block text-sm font-medium text-stone-800">
          Language
          <select
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
            className="mt-1 w-full rounded border border-stone-300 bg-white px-3 py-1.5 text-sm"
          >
            <option value="en">English</option>
            <option value="fr">French</option>
          </select>
        </label>
      </div>

      {children}

      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-stone-200 pt-3">
        <label className="flex items-center gap-2 text-sm font-medium text-stone-900">
          <input
            type="checkbox"
            checked={consented}
            onChange={(e) => setConsented(e.target.checked)}
            className="h-4 w-4 rounded border-stone-400"
          />
          <span>This person agreed to be recorded and analysed</span>
        </label>
        <button
          type="button"
          onClick={handleCopy}
          className="rounded border border-stone-300 px-3 py-1 text-xs font-medium text-stone-800 hover:bg-stone-100"
        >
          {copied ? "Copied consent line" : "Copy consent line"}
        </button>
      </div>

      <div>
        <button
          type="submit"
          disabled={!consented || submitDisabled}
          className="rounded bg-stone-900 px-4 py-2 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-50"
        >
          Add interview
        </button>
      </div>
    </form>
  );
}

export default ConsentGate;
