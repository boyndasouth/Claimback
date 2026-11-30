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
