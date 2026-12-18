import Link from "next/link";
import AppShell from "@/components/AppShell";

// The evidence ladder and its weights (Thresholds.level_weights in the backend).
const LADDER = [
  { level: 5, name: "Commitment / money", weight: 5 },
  { level: 4, name: "Specific past behaviour", weight: 4 },
  { level: 3, name: "Current workaround", weight: 3 },
  { level: 2, name: "Opinion", weight: 1 },
  { level: 1, name: "Hypothetical", weight: 0.5 },
  { level: 0, name: "Compliment", weight: 0 },
];

// Two quotes from the same baker in the Fournil interviews (data/fournil/ground_truth.yaml).
const SAME_PERSON = [
  {
    level: 4,
    quote:
      "we throw away around 45 baguettes every evening and it costs us roughly 50 euros a day in flour and energy",
    note: "Counts as evidence: weight 4",
    tone: "border-emerald-500 bg-emerald-50/60",
  },
  {
    level: 0,
    quote: "I love the idea, it sounds brilliant and you are so smart for tackling bakery waste",
    note: "Feels like validation: weight 0",
    tone: "border-amber-500 bg-amber-50/60",
  },
];

const PROMISES = [
  {
    title: "Every quote is real",
    body: "A card only reaches the board if its words are found in what the customer said. Your own questions never count.",
  },
  {
    title: "Python does the counting",
    body: "Verdicts come from fixed rules over the cards you accepted. The model explains them, and every number it writes is checked.",
  },
  {
    title: "You call it first",
    body: "The agent's verdict stays hidden until you make your own blind call, and Supported needs a written case against.",
  },
];

export default function HomePage() {
  return (
    <AppShell projectId={1}>
      <section className="grid gap-12 lg:grid-cols-[1.05fr_1fr] lg:items-start lg:gap-16">
        <div className="space-y-7 pt-2">
          <p className="text-sm font-medium text-stone-600">
            Demo project: Fournil, eight interviews about bread waste in independent bakeries
          </p>
          <h1 className="font-serif text-[2.6rem] font-semibold leading-[1.05] tracking-tight text-stone-900 sm:text-[3.25rem]">
            Hear what customers said, not what you hoped.
          </h1>
          <p className="max-w-[34rem] text-lg leading-relaxed text-stone-700">
            Verbatim reads your interviews, pulls out the exact words, and grades how much each one
            really tells you. Polite praise weighs nothing. What people already do, and pay for,
            weighs the most.
          </p>
          <div className="flex flex-wrap gap-3 pt-1">
            <Link
              href="/p/1/board"
              className="inline-flex h-11 items-center rounded bg-stone-900 px-5 text-[15px] font-medium text-white transition-colors duration-300 ease-calm hover:bg-black"
            >
              Open the evidence board
            </Link>
            <Link
              href="/p/1/verdict/2"
              className="inline-flex h-11 items-center rounded bg-white px-5 text-[15px] font-medium text-stone-900 shadow-soft transition-shadow duration-300 ease-calm hover:shadow-lift"
            >
              Make a blind call on H2
            </Link>
          </div>
        </div>

        <figure className="rounded-card border border-stone-300/80 bg-white p-6 shadow-soft sm:p-7">
          <figcaption className="mb-5 flex items-baseline justify-between gap-4">
            <span className="font-serif text-lg font-semibold text-stone-900">The evidence ladder</span>
            <span className="text-xs text-stone-500">weight per card</span>
          </figcaption>
          <ol className="space-y-2.5">
            {LADDER.map((rung) => (
              <li key={rung.level} className="grid grid-cols-[2.25rem_1fr_6.5rem] items-center gap-3">
                <span className="text-sm font-semibold tabular-nums text-stone-900">L{rung.level}</span>
                <span className="text-sm text-stone-700">{rung.name}</span>
                <span className="flex items-center gap-2">
                  <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-stone-100">
                    <span
                      className="block h-full rounded-full bg-emerald-500"
                      style={{ width: `${(rung.weight / 5) * 100}%` }}
                    />
                  </span>
                  <span className="w-6 text-right text-xs tabular-nums text-stone-500">
                    {rung.weight}
                  </span>
                </span>
              </li>
            ))}
          </ol>

          <div className="mt-7 border-t border-stone-200 pt-6">
            <p className="mb-3 text-sm text-stone-600">Same baker, same interview:</p>
            <div className="space-y-3">
              {SAME_PERSON.map((q) => (
                <blockquote key={q.level} className={`rounded border-l-[3px] px-4 py-3 ${q.tone}`}>
                  <p className="font-quote text-[1.05rem] leading-relaxed text-stone-900">“{q.quote}”</p>
                  <footer className="mt-1.5 text-xs font-medium text-stone-600">
                    L{q.level}. {q.note}
                  </footer>
                </blockquote>
              ))}
            </div>
          </div>
        </figure>
      </section>

      <section aria-label="How Verbatim keeps you honest" className="mt-16 grid gap-x-10 gap-y-8 border-t border-stone-300/70 pt-10 sm:grid-cols-3">
        {PROMISES.map((p) => (
          <div key={p.title} className="space-y-2">
            <h2 className="font-serif text-lg font-semibold text-stone-900">{p.title}</h2>
            <p className="text-[15px] leading-relaxed text-stone-700">{p.body}</p>
          </div>
        ))}
      </section>
    </AppShell>
  );
}
