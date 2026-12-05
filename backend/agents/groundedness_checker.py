"""Agent 11 — Groundedness Checker (§5, §5.2).

Uses the ``guardian`` model tier (an LLM judge; see config/models.yaml) to verify that every sentence in the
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


_QUOTE_BIGRAM_COVERAGE = 0.85
_TAG_RE = re.compile(r"\[(S\d+)\]")


def _tokens(text: str) -> list[str]:
    # Fold non-breaking hyphens/spaces the writer emits so "post‑service" matches.
    text = text.replace("‑", "-").replace(" ", " ")
    return re.findall(r"[a-z0-9]+", _TAG_RE.sub(" ", text.lower()))


def _is_faithful_quote(span: str, sources: dict[str, SourceRef]) -> bool:
    """True when *span* carries [S#] tags and restates those sources nearly verbatim.

    At least 85% of the span's word bigrams must appear in the cited source
    text, and every number in the span must appear there too — a changed
    deadline or amount ("10 days" for "30 days") is never excused.
    """
    keys = [k for k in _TAG_RE.findall(span) if k in sources]
    if not keys:
        return False
    src_tokens = _tokens(" ".join(sources[k].text for k in keys))
    span_tokens = _tokens(span)
    if len(span_tokens) < 4:
        return False
    numbers = {t for t in span_tokens if t.isdigit()}
    if not numbers <= set(src_tokens):
        return False
    src_bigrams = set(zip(src_tokens, src_tokens[1:], strict=False))
    span_bigrams = list(zip(span_tokens, span_tokens[1:], strict=False))
    covered = sum(b in src_bigrams for b in span_bigrams)
    return covered / len(span_bigrams) >= _QUOTE_BIGRAM_COVERAGE


_MONTHS = {
    m: i
    for i, names in enumerate(
        [("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"),
         ("may",), ("jun", "june"), ("jul", "july"), ("aug", "august"),
         ("sep", "sept", "september"), ("oct", "october"), ("nov", "november"),
         ("dec", "december")],
        start=1,
    )
    for m in names
}
_MONTH_RE = "|".join(sorted(_MONTHS, key=len, reverse=True))
_DATE_RES = (
    # 2027-05-16
    (re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b"), lambda g: (g[0], g[1], g[2])),
    # May 16, 2027 / May 16 2027 / May 16th, 2027
    (re.compile(rf"\b({_MONTH_RE})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b"),
     lambda g: (g[2], _MONTHS[g[0]], g[1])),
    # 16 May 2027
    (re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH_RE})\.?,?\s+(\d{{4}})\b"),
     lambda g: (g[2], _MONTHS[g[1]], g[0])),
)
_NUMBER_WORDS = re.compile(
    r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|"
    r"twenty|thirty|forty|forty-five|fifty|sixty|seventy|eighty|ninety|hundred)\b"
)
# Claims a date match can't vouch for; the judge's verdict stands on these.
_RISKY = ("prior authoriz", "prior-authoriz", "attached", "enclosed")


def _is_record_date_sentence(span: str, case_facts: dict[str, str]) -> bool:
    """True when *span* only states dates that match the case record.

    The judge rejects deadline sentences whose reason itself says the record
    supports them ("2027-05-16, not May 16 2027"). Such a flag is dropped
    when every date in the span is a case-record date, the span has no other
    number (a "within 90 days" claim still needs its source), and it makes
    no claim the dates can't cover: prior authorization, attachments,
    expedited review when ineligible, external review when unavailable.
    """
    record_dates = set()
    for key, value in case_facts.items():
        if key.endswith(("_deadline", "_date")):
            m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", value.strip())
            if m:
                record_dates.add(tuple(int(x) for x in m.groups()))
    text = _TAG_RE.sub(" ", span).replace("**", "").replace("‑", "-").replace(" ", " ")
    text = text.lower()
    found: list[tuple[int, int, int]] = []
    for pattern, order in _DATE_RES:
        for m in pattern.finditer(text):
            y, mo, d = order(m.groups())
            found.append((int(y), int(mo), int(d)))
        text = pattern.sub(" ", text)
    if not found or not set(found) <= record_dates:
        return False
    if re.search(r"\d", text) or _NUMBER_WORDS.search(text):
        return False
    if any(r in text for r in _RISKY):
        return False
    if "expedit" in text and case_facts.get("expedited_review_eligible") != "True":
        return False
    return not ("external" in text and case_facts.get("external_review_available") != "True")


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
            # The judge also rejects near-verbatim quotes of the cited source
            # ("repetition", "does not exclusively apply"); drop those.
            # It also rejects deadline sentences that match the case record.
            kept = [
                s for s in flagged_spans
                if not _is_faithful_quote(s.span, sources_for_template)
                and not _is_record_date_sentence(s.span, input.case_facts)
            ]
            if len(kept) < len(flagged_spans):
                logger.info(
                    "GroundednessChecker: dropped %d flag(s) on faithful quotes "
                    "or record-matching dates",
                    len(flagged_spans) - len(kept),
                )
            flagged_spans = kept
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
