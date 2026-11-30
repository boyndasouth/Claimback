"""Server-side gate for approving an appeal draft (SPEC §5.3).

Both approval entry points use it: the web UI (``POST /api/cases/{id}/approve``)
and Orchestrate (``/tools/case_approve``). The UI already hides the button and
the chat agent is told the rule, but neither is enforcement: this is.
"""
from __future__ import annotations

from app.models import CaseStatus
from db.models import Case, Draft


def approval_blocker(case: Case, draft: Draft | None) -> str | None:
    """Return why *case* can't be approved yet, or None if it can.

    A case can be approved only when the pipeline finished
    (``awaiting_approval``) and its latest draft passed the groundedness check.
    """
    if draft is None:
        return "No draft found for this case"
    if case.status != CaseStatus.AWAITING_APPROVAL:
        return (
            f"Case is '{case.status}', not 'awaiting_approval'; "
            "only a finished, verified draft can be approved"
        )
    report = draft.grounding_report if isinstance(draft.grounding_report, dict) else {}
    if not report.get("passed"):
        return (
            "The latest draft did not pass the groundedness check; "
            "edit and re-verify it before approving"
        )
    return None
