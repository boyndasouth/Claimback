"""Agent 11 — Groundedness Checker (§5, §5.2).

Uses the Granite Guardian model tier to verify that every sentence in the
appeal draft is grounded in a cited source.  Returns a
:class:`~app.models.GroundingReport` whose ``passed`` flag drives the
Writer ⇄ Guardian self-correction loop.
"""
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from app.models import (
    AgentResult,
    CaseContext,
    CheckerInput,
    FlaggedSpan,
    GroundingReport,
    SourceRef,
)
from services.json_utils import extract_json_block
from services.tracing import trace
from services.watsonx import get_client

logger = logging.getLogger(__name__)

_PROMPTS_DIR = Path(__file__).parent.parent.parent / "prompts"
_JINJA_ENV = Environment(loader=FileSystemLoader(str(_PROMPTS_DIR)), autoescape=False)


def _extract_json_block(text: str) -> str:
    """Return the first complete JSON value in *text* (see services.json_utils)."""
    return extract_json_block(text)


def _count_sentences(text: str) -> int:
    """Count the sentences that could carry a factual claim.

    Headings, bold-only lines, the salutation/closing ("Dear ...,", "Sincerely,")
    and short label lines without terminal punctuation (date, RE line,
    signature) are excluded, so boilerplate doesn't dilute the score.
    """
    kept: list[str] = []
    for raw in text.splitlines():
        line = raw.strip().lstrip("-*>0123456789. ").strip()
        if not line or raw.lstrip().startswith("#"):
            continue
        if re.fullmatch(r"\*\*[^*]+\*\*:?", line) or line.endswith(","):
            continue
        if not re.search(r"[.!?](\s|$)", line) and len(line.split()) < 12:
            continue
        kept.append(line)
    sentences = re.split(r"(?<=[.!?])\s+", " ".join(kept))
    return max(len([x for x in sentences if x.strip()]), 1)


class GroundednessChecker:
    """Agent 11 — Groundedness Checker.

    Calls the ``guardian`` model tier with the draft and all cited sources.
    Returns a :class:`GroundingReport`.  If the Guardian API is unavailable,
    falls back to the ``routing`` tier (SPEC §20 fallback).
    """

    name = "groundedness_checker"

    @trace(prompt_version="v2")
    async def run(
        self,
        input: CheckerInput,  # noqa: A002
        ctx: CaseContext,
    ) -> AgentResult[GroundingReport]:
        """Check the groundedness of *input.draft* against *input.sources*.

        Parameters
        ----------
        input:
            Draft to check plus the SourceRef list.
        ctx:
            Ambient case context.
        """
        start = time.monotonic()

        # ── Render prompt ─────────────────────────────────────────────────────
        template = _JINJA_ENV.get_template("groundedness_checker/v2.md")
        # Build a sources dict keyed by S# for template rendering
        sources_for_template: dict[str, SourceRef] = dict(input.draft.citations)
        # Also include any extra sources passed directly (not yet cited)
        for i, src in enumerate(input.sources, start=len(sources_for_template) + 1):
            key = f"S{i}"
            if key not in sources_for_template:
                sources_for_template[key] = src

        raw_template = template.render(
            body_markdown=input.draft.body_markdown,
            sources={k: v.model_dump() for k, v in sources_for_template.items()},
            case_facts=input.case_facts,
        )
        prompt = re.sub(r"^---\n.*?\n---\n", "", raw_template, flags=re.DOTALL).strip()

        # ── Call watsonx (guardian tier; fall back to routing) ────────────────
        client = get_client()
        try:
            generated_text, tokens_in, tokens_out = await client.generate(
                model_tier="guardian",
                prompt=prompt,
                max_new_tokens=512,
            )
        except Exception as exc:
            logger.warning(
                "GroundednessChecker: guardian tier unavailable (%s), "
                "falling back to routing tier.",
                exc,
            )
            generated_text, tokens_in, tokens_out = await client.generate(
                model_tier="routing",
                prompt=prompt,
                max_new_tokens=512,
            )

        # ── Parse response ────────────────────────────────────────────────────
        json_str = _extract_json_block(generated_text)
        try:
            parsed = json.loads(json_str)
            # The judge sometimes lists sentences it then calls supported;
            # keep only entries it explicitly marks unsupported.
            flagged_spans = [
                FlaggedSpan(span=item["span"], reason=item.get("reason", ""))
                for item in parsed.get("flagged_spans", [])
                if item.get("supported", False) is not True
            ]
            # Score in code from the flags: the model's self-reported score
            # didn't track its own flag count from run to run.
            total = _count_sentences(input.draft.body_markdown)
            groundedness_score = round(max(0.0, (total - len(flagged_spans)) / total), 4)
            passed = not flagged_spans and groundedness_score >= 0.95
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise ValueError(
                f"GroundednessChecker: could not parse model response: {exc!r}\n"
                f"Raw: {generated_text!r}"
            ) from exc

        latency_ms = int((time.monotonic() - start) * 1000)

        return AgentResult[GroundingReport](
            output=GroundingReport(
                passed=passed,
                flagged_spans=flagged_spans,
                groundedness_score=groundedness_score,
            ),
            confidence=groundedness_score,
            sources=[],
            trace_id=ctx.trace_id,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            latency_ms=latency_ms,
        )
