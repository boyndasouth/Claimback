import Link from "next/link";
import type { Escalation } from "@/lib/api";

/** What each pipeline step was doing, in words a claimant understands. */
const STEP_NAMES: Record<string, string> = {
  document_extractor: "reading the denial letter",
  pii_redactor: "removing personal details",
  denial_classifier: "working out why the claim was denied",
  policy_retriever: "finding the relevant policy text",
  regulation_deadline: "working out the appeal deadlines",
  code_validator: "checking the billing codes",
  evidence_builder: "building the evidence checklist",
  appeal_writer: "writing the appeal letter",
  groundedness_checker: "checking the letter against the policy",
  success_scorer: "estimating the chance of success",
};

/**
 * Shown when a case was sent to human review before any appeal draft was
 * written (for example, the denial letter could not be read). Explains it in
 * plain words, with the failing step's error tucked away for whoever reviews.
 */
export default function EscalationNotice({
  caseId,
  escalation,
}: {
  caseId: string;
  escalation: Escalation;
}) {
  const step = escalation.agent
    ? STEP_NAMES[escalation.agent] ?? escalation.agent.replace(/_/g, " ")
    : null;

  return (
    <div className="rounded-md border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900 space-y-2">
      <p className="font-semibold">This case needs a person to look at it.</p>
      <p>
        {step
          ? `ClaimBack stopped while ${step}, before it could write an appeal letter.`
          : "ClaimBack stopped before it could write an appeal letter."}{" "}
        No draft was created, so there is nothing to review or approve yet.
        Check that the denial letter is complete and readable, then start a
        new case.
      </p>
      {escalation.error && (
        <details className="text-xs text-amber-800">
          <summary className="cursor-pointer">Technical details</summary>
          <pre className="mt-1 whitespace-pre-wrap font-mono">
            {escalation.agent ? `${escalation.agent}: ` : ""}
            {escalation.error}
          </pre>
        </details>
      )}
      <div className="flex flex-wrap gap-2 pt-1">
        <Link href="/cases/new" className="btn-primary">
          Start a new case
        </Link>
        <Link href={`/cases/${caseId}/trace`} className="btn-secondary">
          View trace
        </Link>
      </div>
    </div>
  );
}
