"""Unit tests for Agent 11 — Groundedness Checker."""
from __future__ import annotations

import json
import pathlib
import sys
from unittest.mock import AsyncMock, MagicMock, patch

_REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO_ROOT / "backend"))

from app.models import (
    AgentResult,
    AppealDraft,
    CaseContext,
    CheckerInput,
    GroundingReport,
    SourceRef,
)


def _make_ctx() -> CaseContext:
    return CaseContext(case_id="c1", user_id="u1", trace_id="t1")


def _make_checker_input(cited: bool = True) -> CheckerInput:
    src = SourceRef(clause_id="c1", doc_id="d1", section="§4", text="medically necessary")
    citations = {"S1": src} if cited else {}
    draft = AppealDraft(
        body_markdown="The service is medically necessary [S1]." if cited else "The service is medically necessary.",
        citations=citations,
        version=1,
    )
    return CheckerInput(draft=draft, sources=[src])


class TestGroundednessChecker:
    def test_fully_cited_draft_passes(self) -> None:
        from agents.groundedness_checker import GroundednessChecker

        mock_response = json.dumps({
            "passed": True,
            "flagged_spans": [],
            "groundedness_score": 0.98,
        })
        mock_client = MagicMock()
        mock_client.generate = AsyncMock(return_value=(mock_response, 80, 30))

        with patch("agents.groundedness_checker.get_client", return_value=mock_client):
            agent = GroundednessChecker()
            inp = _make_checker_input(cited=True)
            ctx = _make_ctx()

            import asyncio
            result: AgentResult[GroundingReport] = asyncio.run(agent.run(inp, ctx))

        assert result.output.passed is True
        assert len(result.output.flagged_spans) == 0
        # Score is computed from flags (none here), not taken from the model.
        assert result.output.groundedness_score == 1.0

    def test_uncited_sentence_fails(self) -> None:
        from agents.groundedness_checker import GroundednessChecker

        mock_response = json.dumps({
            "passed": False,
            "flagged_spans": [
                {"span": "The service is medically necessary.", "reason": "No citation provided."}
            ],
            "groundedness_score": 0.0,
        })
        mock_client = MagicMock()
        mock_client.generate = AsyncMock(return_value=(mock_response, 80, 30))

        with patch("agents.groundedness_checker.get_client", return_value=mock_client):
            agent = GroundednessChecker()
            inp = _make_checker_input(cited=False)
            ctx = _make_ctx()

            import asyncio
            result: AgentResult[GroundingReport] = asyncio.run(agent.run(inp, ctx))

        assert result.output.passed is False
        assert len(result.output.flagged_spans) == 1
        assert result.output.flagged_spans[0].reason == "No citation provided."

    def test_guardian_fallback_to_routing(self) -> None:
        """When guardian tier fails, falls back to routing tier."""
        from agents.groundedness_checker import GroundednessChecker

        good_response = json.dumps({
            "passed": True,
            "flagged_spans": [],
            "groundedness_score": 0.96,
        })

        call_count = [0]

        async def _mock_generate(model_tier, prompt, **kw):
            call_count[0] += 1
            if model_tier == "guardian":
                raise RuntimeError("guardian unavailable")
            return good_response, 80, 30

        mock_client = MagicMock()
        mock_client.generate = AsyncMock(side_effect=_mock_generate)

        with patch("agents.groundedness_checker.get_client", return_value=mock_client):
            agent = GroundednessChecker()
            inp = _make_checker_input(cited=True)
            ctx = _make_ctx()

            import asyncio
            result: AgentResult[GroundingReport] = asyncio.run(agent.run(inp, ctx))

        assert result.output.passed is True
        assert call_count[0] == 2  # guardian failed, routing succeeded


class TestCaseFactsAndScoring:
    def test_case_facts_rendered_into_prompt(self) -> None:
        import asyncio

        from agents.groundedness_checker import GroundednessChecker

        mock_client = MagicMock()
        mock_client.generate = AsyncMock(return_value=('{"flagged_spans": []}', 10, 5))
        inp = _make_checker_input(cited=True)
        inp.case_facts = {"internal_appeal_deadline": "2025-08-01"}
        with patch("agents.groundedness_checker.get_client", return_value=mock_client):
            asyncio.run(GroundednessChecker().run(inp, _make_ctx()))

        prompt = mock_client.generate.await_args.kwargs["prompt"]
        assert "internal_appeal_deadline: 2025-08-01" in prompt

    def test_score_computed_from_flags(self) -> None:
        import asyncio

        from agents.groundedness_checker import GroundednessChecker

        body = (
            "# Appeal\n\nDear Claims Department,\n\n"
            "I am appealing the denial dated 2025-02-01. "
            "The plan covers medically necessary care [S1]. "
            "The plan always pays in full. "
            "Please reverse the denial.\n\nSincerely,\n[Patient name]"
        )
        src = SourceRef(clause_id="c1", doc_id="d1", section="§4", text="medically necessary")
        inp = CheckerInput(
            draft=AppealDraft(body_markdown=body, citations={"S1": src}, version=1),
            sources=[src],
        )
        mock_client = MagicMock()
        mock_client.generate = AsyncMock(return_value=(json.dumps({
            "flagged_spans": [{"span": "The plan always pays in full.", "reason": "unsupported"}],
            "groundedness_score": 0.1,  # ignored
        }), 10, 5))
        with patch("agents.groundedness_checker.get_client", return_value=mock_client):
            out = asyncio.run(GroundednessChecker().run(inp, _make_ctx())).output

        # 4 content sentences (heading, salutation, closing, signature excluded), 1 flagged.
        assert out.groundedness_score == 0.75
        assert out.passed is False


def test_case_facts_includes_plan_and_evidence() -> None:
    from datetime import date
    from decimal import Decimal

    from agents.appeal_writer import case_facts
    from app.models import (
        AppealPlan,
        EvidenceChecklist,
        EvidenceItem,
        ExtractedClaim,
        WriterInput,
    )

    src = SourceRef(clause_id="c1", doc_id="d1", section="§4", text="x")
    wi = WriterInput(
        checklist=EvidenceChecklist(items=[EvidenceItem(
            item_id="E1", description="Physician letter", rationale="r", priority="high")]),
        claim=ExtractedClaim(
            claim_id="CLM-1", payer="Acme", plan_type="employer", state="CA",
            service_date=date(2025, 1, 15), denial_date=date(2025, 2, 1),
            cpt_codes=["99213"], icd10_codes=["Z00.00"], billed_amount=Decimal("450.00"),
            denial_reason_text="Not medically necessary", denial_reason_code="CO-50",
            field_confidence={},
        ),
        clauses=[],
        issues=[],
        plan=AppealPlan(
            internal_appeal_deadline=date(2025, 8, 1), external_review_available=True,
            external_review_deadline=date(2025, 10, 1), expedited_eligible=False,
            rule_sources=[src],
        ),
    )
    facts = case_facts(wi)
    assert facts["claim_id"] == "CLM-1"
    assert facts["internal_appeal_deadline"] == "2025-08-01"
    assert facts["external_review_deadline"] == "2025-10-01"
    assert facts["evidence_E1"] == "Physician letter (high priority)"


def test_flags_marked_supported_are_dropped() -> None:
    import asyncio

    from agents.groundedness_checker import GroundednessChecker

    mock_client = MagicMock()
    mock_client.generate = AsyncMock(return_value=(json.dumps({"flagged_spans": [
        {"span": "The deadline is April 15 2026.", "supported": True, "reason": "matches record"},
        {"span": "Prior authorization was obtained.", "supported": False, "reason": "not in inputs"},
    ]}), 10, 5))
    with patch("agents.groundedness_checker.get_client", return_value=mock_client):
        out = asyncio.run(GroundednessChecker().run(_make_checker_input(), _make_ctx())).output

    assert [s.span for s in out.flagged_spans] == ["Prior authorization was obtained."]
    assert out.passed is False


_S1_TEXT = (
    "9.1 Internal Appeal\nYou must submit a written appeal within 90 days of receiving the "
    "denial notice. BluePeak Health will issue a decision within 30 days for post-service "
    "claims and 60 days for pre-service claims."
)
_S4_TEXT = (
    "Section 5: Medical Necessity Criteria\n\"Medically Necessary\" means services or supplies "
    "that are: Required for the diagnosis or treatment of an illness, injury, or condition; "
    "Consistent with the symptoms, diagnosis, and treatment of the member's condition. The Plan "
    "uses nationally recognized clinical guidelines (InterQual, MCG Health) in evaluating "
    "medical necessity."
)


def _quote_sources() -> dict[str, SourceRef]:
    return {
        "S1": SourceRef(clause_id="a", doc_id="d", section="9.1", text=_S1_TEXT),
        "S4": SourceRef(clause_id="b", doc_id="d", section="5", text=_S4_TEXT),
    }


class TestFaithfulQuote:
    def test_near_verbatim_quotes_are_faithful(self) -> None:
        from agents.groundedness_checker import _is_faithful_quote

        for span in (
            "BluePeak Health will issue a decision within 30 days for post‑service claims [S1].",
            ("The Plan uses nationally recognized clinical guidelines (InterQual, MCG Health) "
             "in evaluating medical necessity [S4]."),
        ):
            assert _is_faithful_quote(span, _quote_sources()), span

    def test_changed_number_negation_or_new_claim_is_not_faithful(self) -> None:
        from agents.groundedness_checker import _is_faithful_quote

        for span in (
            "BluePeak Health will issue a decision within 10 days for post-service claims [S1].",
            "You must submit a written appeal within 180 days of receiving the denial notice [S1].",
            "The Plan does not use clinical guidelines in evaluating medical necessity [S4].",
            "The plan covers all physical therapy without limits [S4].",
        ):
            assert not _is_faithful_quote(span, _quote_sources()), span

    def test_untagged_or_wrong_tag_is_not_faithful(self) -> None:
        from agents.groundedness_checker import _is_faithful_quote

        span = "BluePeak Health will issue a decision within 30 days for post-service claims"
        assert not _is_faithful_quote(span, _quote_sources())
        assert not _is_faithful_quote(span + " [S4].", _quote_sources())

    def test_checker_drops_flag_on_faithful_quote(self) -> None:
        import asyncio

        from agents.groundedness_checker import GroundednessChecker

        quote = "BluePeak Health will issue a decision within 30 days for post-service claims [S1]."
        bad = "Prior authorization was obtained before the service."
        srcs = _quote_sources()
        inp = CheckerInput(
            draft=AppealDraft(body_markdown=f"{quote} {bad}", citations={"S1": srcs["S1"]}, version=1),
            sources=[],
        )
        mock_client = MagicMock()
        mock_client.generate = AsyncMock(return_value=(json.dumps({"flagged_spans": [
            {"span": quote, "supported": False, "reason": "does not exclusively apply"},
            {"span": bad, "supported": False, "reason": "not in inputs"},
        ]}), 10, 5))
        with patch("agents.groundedness_checker.get_client", return_value=mock_client):
            out = asyncio.run(GroundednessChecker().run(inp, _make_ctx())).output

        assert [s.span for s in out.flagged_spans] == [bad]


_FACTS = {
    "denial_date": "2026-02-14",
    "internal_appeal_deadline": "2027-04-01",
    "external_review_available": "True",
    "external_review_deadline": "2027-05-16",
    "expedited_review_eligible": "False",
}


class TestRecordDateSentence:
    def test_deadline_sentences_matching_record_are_excused(self) -> None:
        from agents.groundedness_checker import _is_record_date_sentence

        for span in (
            "I understand I have the right to request an external independent review by 2027‑05‑16.",
            ("Please note that this appeal is being submitted before the internal‑appeal "
             "deadline of **April 1, 2027**."),
            ("The internal appeal deadline is April 1 2027, and an external review may be "
             "requested by 16 May 2027."),
            "I must submit this written appeal by April 1st, 2027 [S1].",
        ):
            assert _is_record_date_sentence(span, _FACTS), span

    def test_wrong_date_or_extra_claims_are_not_excused(self) -> None:
        from agents.groundedness_checker import _is_record_date_sentence

        for span in (
            "I may request an external review by May 30, 2027.",            # wrong date
            "I am submitting this appeal within sixty days, before April 1, 2027.",
            "The appeal must be filed within 90 days, by April 1, 2027 [S1].",
            "I am requesting an expedited review before April 1, 2027.",     # ineligible
            "Prior authorization was obtained before April 1, 2027.",
            "The plan always pays in full.",                                  # no date
        ):
            assert not _is_record_date_sentence(span, _FACTS), span

    def test_external_review_needs_availability(self) -> None:
        from agents.groundedness_checker import _is_record_date_sentence

        facts = {**_FACTS, "external_review_available": "False"}
        assert not _is_record_date_sentence(
            "I may request an external review by May 16, 2027.", facts)

    def test_checker_drops_record_date_flag(self) -> None:
        import asyncio

        from agents.groundedness_checker import GroundednessChecker

        ok = "My internal appeal deadline is April 1, 2027."
        bad = "My internal appeal deadline is April 15, 2027."
        inp = _make_checker_input()
        inp.case_facts = _FACTS
        mock_client = MagicMock()
        mock_client.generate = AsyncMock(return_value=(json.dumps({"flagged_spans": [
            {"span": ok, "supported": False, "reason": "2027-04-01, not April 1 2027"},
            {"span": bad, "supported": False, "reason": "record says 2027-04-01"},
        ]}), 10, 5))
        with patch("agents.groundedness_checker.get_client", return_value=mock_client):
            out = asyncio.run(GroundednessChecker().run(inp, _make_ctx())).output

        assert [s.span for s in out.flagged_spans] == [bad]
