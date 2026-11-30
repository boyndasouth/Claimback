"""GET /api/evals/latest serves the latest main eval run, not other result files."""
from __future__ import annotations

import json
import os


async def test_latest_main_eval_ignores_other_result_files(tmp_path, monkeypatch):
    from app import api

    (tmp_path / "2026-11-29T10-00-00-000000Z.json").write_text(json.dumps({"run": "old"}))
    (tmp_path / "2026-11-30T17-56-17-771750Z.json").write_text(json.dumps({"run": "new"}))
    # Written last, but not a main eval run.
    e2e = tmp_path / "eval_e2e_2026-11-30.json"
    e2e.write_text(json.dumps({"run": "e2e"}))
    old = tmp_path / "2026-11-29T10-00-00-000000Z.json"
    os.utime(old, (2_000_000_000, 2_000_000_000))  # newest mtime must not win
    monkeypatch.setattr(api, "_EVALS_RESULTS", tmp_path)

    out = await api.api_evals_latest()

    assert out["file"] == "2026-11-30T17-56-17-771750Z.json"
    assert out["results"] == {"run": "new"}


async def test_latest_eval_reports_its_source(tmp_path, monkeypatch):
    """/evals says whether it shows a CI run; older files count as local runs."""
    from app import api

    monkeypatch.setattr(api, "_EVALS_RESULTS", tmp_path)
    (tmp_path / "2026-11-29T10-00-00-000000Z.json").write_text(json.dumps({"run": "old"}))
    out = await api.api_evals_latest()
    assert out["source"] == {"kind": "local"}

    ci = {"kind": "ci", "run_id": "42", "run_url": "https://github.com/o/r/actions/runs/42"}
    (tmp_path / "2026-12-01T03-00-00-000000Z.json").write_text(
        json.dumps({"run": "ci", "source": ci})
    )
    out = await api.api_evals_latest()
    assert out["file"] == "2026-12-01T03-00-00-000000Z.json"
    assert out["source"] == ci


def test_eval_run_source_detects_github_actions():
    from evals.run import _run_source

    assert _run_source({}) == {"kind": "local"}
    src = _run_source({
        "GITHUB_ACTIONS": "true",
        "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_REPOSITORY": "o/r",
        "GITHUB_RUN_ID": "42",
        "GITHUB_WORKFLOW": "Full eval suite (all metrics)",
        "GITHUB_EVENT_NAME": "schedule",
        "GITHUB_REF_NAME": "main",
        "GITHUB_SHA": "abc",
    })
    assert src["kind"] == "ci"
    assert src["run_url"] == "https://github.com/o/r/actions/runs/42"
    assert src["event"] == "schedule"
