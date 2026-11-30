"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  createCase,
  runPipeline,
  listReplayCases,
  REPLAY_MODE,
  type ReplayCaseDetail,
} from "@/lib/api";
import { SAMPLE_DENIAL } from "@/lib/sampleDenial";


// ── Replay-mode case picker ───────────────────────────────────────────────────

function humanise(value: string): string {
  const words = value.replace(/_/g, " ").toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function ReplayPicker() {
  const router = useRouter();
  const [cases, setCases] = useState<ReplayCaseDetail[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    listReplayCases()
      .then((r) =>
        setCases(
          r.details ??
            r.cases.map((case_id) => ({ case_id, category: null, status: null })),
        ),
      )
      .catch(() => setCases([]))
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="mx-auto max-w-2xl px-4 py-10">
      {/* Replay mode banner */}
      <div className="mb-6 rounded-md bg-blue-50 border border-blue-200 px-4 py-3 text-sm text-blue-800">
        <span className="font-semibold">Replay mode:</span> recorded runs from
        the live system. No watsonx credentials required.
      </div>

      <h1 className="text-2xl font-bold text-gray-900 mb-2">
        Pick a sample case
      </h1>
      <p className="text-sm text-gray-500 mb-8">
        These are pre-recorded pipeline runs. Select one to explore the full
        analysis, appeal draft, and agent trace.
      </p>

      {loading ? (
        <div className="text-sm text-gray-400">Loading sample cases…</div>
      ) : cases.length === 0 ? (
        <div className="rounded-md bg-amber-50 border border-amber-200 px-3 py-2 text-sm text-amber-700">
          No replay fixtures found. Run{" "}
          <code className="font-mono">make record-replay</code> to generate
          them.
        </div>
      ) : (
        <ul className="divide-y divide-gray-100 rounded-lg border border-gray-200 overflow-hidden">
          {cases.map((c) => (
            <li key={c.case_id}>
              <button
                onClick={() => router.push(`/cases/${c.case_id}`)}
                className="w-full text-left px-4 py-3 text-sm hover:bg-gray-50 transition-colors"
              >
                <span className="font-medium text-gray-900">
                  {c.category ? humanise(c.category) : "Recorded case"}
                </span>
                {c.status && (
                  <span className="ml-2 rounded bg-gray-100 px-1.5 py-0.5 text-xs text-gray-600">
                    {humanise(c.status)}
                  </span>
                )}
                <span className="block font-mono text-xs text-gray-400 mt-0.5">
                  {c.case_id}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// ── Live upload form ──────────────────────────────────────────────────────────

function LiveForm() {
  const router = useRouter();
  const [denialText, setDenialText] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!denialText.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const { case_id } = await createCase("demo");
      await runPipeline(case_id, denialText);
      router.push(`/cases/${case_id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start analysis");
      setLoading(false);
    }
  }

  return (
    <div className="mx-auto max-w-2xl px-4 py-10">
      <h1 className="text-2xl font-bold text-gray-900 mb-2">
        Start a new appeal case
      </h1>
      <p className="text-sm text-gray-500 mb-8">
        Paste the text from your denial letter. The analysis pipeline will
        extract key information and build a cited appeal draft.
      </p>

      <form onSubmit={handleSubmit} className="space-y-5">
        <div>
          <div className="flex items-center justify-between mb-2">
            <label
              htmlFor="denial-text"
              className="block text-sm font-medium text-gray-700"
            >
              Denial letter text
            </label>
            <button
              type="button"
              onClick={() => setDenialText(SAMPLE_DENIAL)}
              className="text-xs text-blue-600 hover:underline"
            >
              Use sample denial
            </button>
          </div>
          <textarea
            id="denial-text"
            value={denialText}
            onChange={(e) => setDenialText(e.target.value)}
            rows={14}
            placeholder="Paste your denial letter text here…"
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-blue-500 resize-y"
            required
          />
        </div>

        {error && (
          <div className="rounded-md bg-red-50 border border-red-200 px-3 py-2 text-sm text-red-700">
            {error}
          </div>
        )}

        <div className="flex gap-3">
          <button
            type="submit"
            disabled={loading || !denialText.trim()}
            className="btn-primary"
          >
            {loading ? "Starting analysis…" : "Analyse claim"}
          </button>
          <a href="/" className="btn-secondary">
            Cancel
          </a>
        </div>
      </form>
    </div>
  );
}

// ── Page ──────────────────────────────────────────────────────────────────────

export default function NewCasePage() {
  return REPLAY_MODE ? <ReplayPicker /> : <LiveForm />;
}
