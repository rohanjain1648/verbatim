import Link from "next/link";
import AppShell from "@/components/AppShell";

export default function HomePage() {
  return (
    <AppShell projectId={1}>
      <section className="max-w-3xl space-y-6">
        <h1 className="font-serif text-3xl font-bold tracking-tight text-stone-900">
          Fournil — Customer Discovery Evidence Dossier
        </h1>
        <p className="text-base leading-relaxed text-stone-700">
          Daily bread-demand forecasting for independent French bakeries. Eight interviews analysed,
          every quote verified verbatim against the transcript, and zero numbers written by a model.
        </p>
        <div className="flex flex-wrap gap-3 pt-2">
          <Link
            href="/p/1/board"
            className="rounded bg-stone-900 px-4 py-2 text-sm font-medium text-white hover:bg-stone-800"
          >
            Open Evidence Board
          </Link>
          <Link
            href="/p/1/verdict/2"
            className="rounded border border-stone-400 bg-white px-4 py-2 text-sm font-medium text-stone-900 hover:bg-stone-100"
          >
            Blind Verdict on H2 (Compliment Trap)
          </Link>
        </div>
      </section>
    </AppShell>
  );
}
