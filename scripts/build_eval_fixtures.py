#!/usr/bin/env python3
"""Build real eval fixtures for ``evals/run.py`` from the generated dataset.

Reads ``data/generated/cases.jsonl`` (ground truth) and the rendered denial
letters in ``data/generated/denial_letters/`` and writes one JSON fixture per
``split == "eval"`` case to ``data/fixtures/eval/<case_id>.json``.

* ``denial_text``  — visible text of the denial letter HTML.
* ``pii_spans``    — patient name, member ID, patient address, provider name and
  NPI, parsed from the letter (they are not kept in cases.jsonl).
* ``gold_clause_ids`` — the chunk id(s) of the policy section that governs the
  case's denial category, in the case's own payer/plan policy. Needs the
  ``chunks`` table populated (``make ingest``) and ``DATABASE_URL`` set; without
  a DB the field is left empty and the retrieval metric is skipped.

Usage::

    python scripts/build_eval_fixtures.py
"""
from __future__ import annotations

import asyncio
import html
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
_GENERATED = _REPO_ROOT / "data" / "generated"
_OUT_DIR = _REPO_ROOT / "data" / "fixtures" / "eval"

# Policy section that governs each denial category (headings from the policy HTML).
_CATEGORY_SECTION = {
    "medical_necessity": "Section 5: Medical Necessity Criteria",
    "prior_authorization": "Section 3: Prior Authorization Requirements",
    "out_of_network": "Section 6: Out-of-Network Coverage",
    "not_covered_benefit": "Section 4: Exclusions and Limitations",
    "coding_error": "Section 8: Claims Submission",
    "administrative": "Section 8: Claims Submission",
}


def _html_to_text(raw: str) -> str:
    body = re.sub(r"<(style|script)\b.*?</\1>", "", raw, flags=re.DOTALL | re.IGNORECASE)
    body = re.sub(r"<br\s*/?>|</(p|div|tr|h\d|li|td|th)>", "\n", body, flags=re.IGNORECASE)
    text = html.unescape(re.sub(r"<[^>]+>", " ", body))
    lines = [re.sub(r"[ \t\u200b]+", " ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def _after(label: str, text: str) -> str | None:
    m = re.search(rf"{label}\s*:?\s*\n?\s*([^\n]+)", text)
    return m.group(1).strip() if m else None


def _pii_spans(text: str) -> list[str]:
    spans: list[str] = []
    name = _after("Patient Name", text)
    if not name:
        m = re.search(r"Dear ([^,\n]+),", text)
        name = m.group(1).strip() if m else None
    if name:
        spans.append(name)
        # Address line printed directly under the patient name in the header.
        m = re.search(rf"^{re.escape(name)}\n([^\n]*\d[^\n]*)$", text, flags=re.MULTILINE)
        if m:
            spans.append(m.group(1).strip())
    if member := re.search(r"\bMBR\d{6,}\b", text):
        spans.append(member.group(0))
    if provider := _after("Provider", text):
        spans.append(provider)
    if npi := re.search(r"/\s*(\d{10})\b", text):
        spans.append(npi.group(1))
    return sorted({s for s in spans if s})


def _policy_file(payer: str, plan_type: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", payer.lower()).strip("_")
    return f"{slug}_{plan_type}.html"


async def _load_gold_index() -> dict[tuple[str, str], list[str]]:
    """Map (source_file, section) → chunk ids from the live DB."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        return {}
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(url)
    index: dict[tuple[str, str], list[str]] = {}
    try:
        async with engine.connect() as conn:
            rows = await conn.execute(
                text("SELECT id, metadata->>'source_file', metadata->>'section' FROM chunks")
            )
            for chunk_id, source_file, section in rows:
                index.setdefault((source_file, section), []).append(str(chunk_id))
    finally:
        await engine.dispose()
    return index


def main() -> int:
    try:
        from dotenv import load_dotenv

        load_dotenv(_REPO_ROOT / ".env")
    except ImportError:
        pass

    gold_index = asyncio.run(_load_gold_index())
    if not gold_index:
        print("WARNING: no chunks loaded (DATABASE_URL unset or empty table); "
              "retrieval gold will be empty.", file=sys.stderr)

    _OUT_DIR.mkdir(parents=True, exist_ok=True)
    written = missing_gold = 0
    with open(_GENERATED / "cases.jsonl", encoding="utf-8") as f:
        cases = [json.loads(line) for line in f if line.strip()]

    for case in cases:
        if case.get("split") != "eval":
            continue
        letter = _GENERATED / "denial_letters" / f"{case['case_id']}.html"
        if not letter.exists():
            print(f"WARNING: missing letter for {case['case_id']}", file=sys.stderr)
            continue
        text = _html_to_text(letter.read_text(encoding="utf-8"))

        section = _CATEGORY_SECTION[case["gt_category"]]
        gold = gold_index.get((_policy_file(case["payer"], case["plan_type"]), section), [])
        if gold_index and not gold:
            missing_gold += 1

        fixture: dict[str, Any] = {
            "case_id": case["case_id"],
            "denial_text": text,
            "ground_truth": {
                "claim_id": case["claim_id"],
                "payer": case["payer"],
                "plan_type": case["plan_type"],
                "state": case["state"],
                "service_date": case["service_date"],
                "denial_date": case["denial_date"],
                "cpt_codes": case["cpt_codes"],
                "icd10_codes": case["icd10_codes"],
                "billed_amount": case["billed_amount"],
                "denial_reason_text": case["denial_reason_text"],
                "denial_reason_code": case["denial_reason_code"],
                "category": case["gt_category"],
                "gold_section": section,
                "gold_clause_ids": gold,
                "has_coding_error": case["gt_has_coding_error"],
                "expected_deadline": case["gt_internal_appeal_deadline"],
            },
            "pii_spans": _pii_spans(text),
        }
        (_OUT_DIR / f"{case['case_id']}.json").write_text(
            json.dumps(fixture, indent=2), encoding="utf-8"
        )
        written += 1

    print(f"Wrote {written} fixtures to {_OUT_DIR}"
          + (f" ({missing_gold} without a gold clause)" if missing_gold else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
