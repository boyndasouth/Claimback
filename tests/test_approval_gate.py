"""Approval is enforced server-side: only finished, grounded drafts (§5.3)."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException


def _case(status: str = "awaiting_approval") -> SimpleNamespace:
    return SimpleNamespace(id="c1", status=status)


def _draft(passed: bool | None = True) -> SimpleNamespace:
    report = None if passed is None else {"passed": passed, "flagged_spans": []}
    return SimpleNamespace(grounding_report=report, approved_by=None, approved_at=None)


@pytest.mark.parametrize(
    ("status", "passed", "allowed"),
    [
        ("awaiting_approval", True, True),
        ("awaiting_approval", False, False),
        ("awaiting_approval", None, False),
        ("needs_human_review", True, False),
        ("drafting", True, False),
        ("ready_to_send", True, False),
    ],
)
def test_approval_blocker(status: str, passed: bool | None, allowed: bool) -> None:
    from services.approval import approval_blocker

    blocker = approval_blocker(_case(status), _draft(passed))  # type: ignore[arg-type]
    assert (blocker is None) is allowed


def test_approval_blocker_without_draft() -> None:
    from services.approval import approval_blocker

    assert approval_blocker(_case(), None) == "No draft found for this case"  # type: ignore[arg-type]


def _session(case: SimpleNamespace, draft: SimpleNamespace) -> MagicMock:
    case_result = MagicMock()
    case_result.scalar_one_or_none.return_value = case
    draft_result = MagicMock()
    draft_result.scalar_one_or_none.return_value = draft
    session = MagicMock()
    session.execute = AsyncMock(side_effect=[case_result, draft_result])
    session.commit = AsyncMock()
    return session


async def test_tools_approve_refuses_ungrounded_draft() -> None:
    from app.tools import ApproveRequest, case_approve

    case, draft = _case("needs_human_review"), _draft(False)
    session = _session(case, draft)
    with pytest.raises(HTTPException) as exc:
        await case_approve(ApproveRequest(case_id="c1", approved_by="u"), "key", session)
    assert exc.value.status_code == 409
    assert case.status == "needs_human_review"
    assert draft.approved_by is None
    session.commit.assert_not_awaited()


async def test_api_approve_accepts_finished_grounded_draft() -> None:
    from app.api import ApproveRequest, api_cases_approve

    case, draft = _case(), _draft(True)
    out = await api_cases_approve("c1", ApproveRequest(approved_by="demo"), _session(case, draft))
    assert out == {"status": "approved", "case_id": "c1"}
    assert case.status == "ready_to_send"
    assert draft.approved_by == "demo"
