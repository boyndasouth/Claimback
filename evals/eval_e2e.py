#!/usr/bin/env python3
"""End-to-end eval: p95 latency and cost per case through the live API (SPEC §10).

Sends eval fixtures (``scripts/build_eval_fixtures.py``) one at a time through a
running backend — ``POST /api/cases`` → ``POST /api/cases/{id}/run`` — polls
until the case reaches a terminal status, then reads ``/api/cases/{id}/trace``.

Latency is wall-clock from the run request to the terminal status, so it
includes every agent, the Writer ⇄ Guardian rewrites, and DB writes. Cases run
sequentially so they don't slow each other down. The public demo's rate limit
is 20 runs / hour / IP, so keep ``--n`` ≤ 20 or restart the backend between runs.

Cost comes from the ``cost_usd`` the tracer records per agent run, which uses
one flat per-token rate for every model (``services/tracing.py``) — treat it as
an estimate; token counts are reported alongside so it can be re-priced.

Usage::

    python evals/eval_e2e.py --n 20              # backend at http://127.0.0.1:8000
    python evals/eval_e2e.py --base-url http://host:8000 --n 5
"""
from __future__ import annotations

import argparse
import datetime
import json
import math
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import httpx

_REPO_ROOT = Path(__file__).resolve().parent.parent
_FIXTURE_DIR = _REPO_ROOT / "data" / "fixtures" / "eval"
_RESULTS_DIR = _REPO_ROOT / "evals" / "results"

TARGET_P95_SECONDS = 120.0
_TERMINAL = {"awaiting_approval", "needs_human_review", "failed", "error", "closed"}


def _p95(values: list[float]) -> float:
    """Nearest-rank 95th percentile."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]


def _run_case(client: httpx.Client, fixture: dict[str, Any], timeout_s: float) -> dict[str, Any]:
    case_id = client.post("/api/cases", json={"user_id": "eval-e2e"}).raise_for_status().json()[
        "case_id"
    ]
    start = time.monotonic()
    client.post(
        f"/api/cases/{case_id}/run", json={"denial_text": fixture["denial_text"]}
    ).raise_for_status()

    status = "unknown"
    while time.monotonic() - start < timeout_s:
        status = client.get(f"/api/cases/{case_id}").raise_for_status().json()["status"]
        if status in _TERMINAL:
            break
        time.sleep(2)
    latency_s = time.monotonic() - start

    runs = client.get(f"/api/cases/{case_id}/trace").raise_for_status().json()["agents"]
    by_agent: dict[str, dict[str, float]] = defaultdict(
        lambda: {"calls": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0}
    )
    for r in runs:
        a = by_agent[r["agent"]]
        a["calls"] += 1
        a["tokens_in"] += r["tokens_in"] or 0
        a["tokens_out"] += r["tokens_out"] or 0
        a["cost_usd"] += r["cost_usd"] or 0.0
    return {
        "fixture_case_id": fixture["case_id"],
        "category": fixture["ground_truth"]["category"],
        "case_id": case_id,
        "status": status,
        "timed_out": status not in _TERMINAL,
        "latency_s": round(latency_s, 1),
        "tokens_in": sum(a["tokens_in"] for a in by_agent.values()),
        "tokens_out": sum(a["tokens_out"] for a in by_agent.values()),
        "cost_usd": round(sum(a["cost_usd"] for a in by_agent.values()), 6),
        "by_agent": dict(by_agent),
    }


def main() -> int:
    p = argparse.ArgumentParser(description="End-to-end latency + cost eval")
    p.add_argument("--base-url", default="http://127.0.0.1:8000")
    p.add_argument("--n", type=int, default=20)
    p.add_argument("--timeout", type=float, default=600.0, help="Per-case timeout (s)")
    args = p.parse_args()

    files = sorted(_FIXTURE_DIR.glob("*.json"))[: args.n]
    if not files:
        print(f"No fixtures in {_FIXTURE_DIR}; run scripts/build_eval_fixtures.py", file=sys.stderr)
        return 1

    results = []
    with httpx.Client(base_url=args.base_url, timeout=30.0) as client:
        client.get("/health").raise_for_status()
        for i, f in enumerate(files, start=1):
            fx = json.loads(f.read_text(encoding="utf-8"))
            try:
                r = _run_case(client, fx, args.timeout)
            except httpx.HTTPStatusError as exc:  # e.g. 429 — record it, keep going
                r = {"fixture_case_id": fx["case_id"], "category": fx["ground_truth"]["category"],
                     "status": f"http_{exc.response.status_code}", "timed_out": True,
                     "latency_s": 0.0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0}
            results.append(r)
            print(f"[{i}/{len(files)}] {r['status']:<20} {r['latency_s']:>6.1f}s  "
                  f"${r['cost_usd']:.4f}  {r['category']}", flush=True)

    done = [r for r in results if not r["timed_out"]]
    latencies = [r["latency_s"] for r in done]
    costs = [r["cost_usd"] for r in done]
    statuses: dict[str, int] = defaultdict(int)
    for r in results:
        statuses[r["status"]] += 1
    p95 = _p95(latencies) if latencies else None
    summary = {
        "timestamp": datetime.datetime.now(datetime.UTC).isoformat().replace("+00:00", "Z"),
        "n_cases": len(results),
        "n_completed": len(done),
        "metrics": {
            "p95_latency_s": p95,
            "median_latency_s": statistics.median(latencies) if latencies else None,
            "max_latency_s": max(latencies) if latencies else None,
            "mean_cost_usd": round(statistics.mean(costs), 6) if costs else None,
            "mean_tokens_in": round(statistics.mean(r["tokens_in"] for r in done)) if done else None,
            "mean_tokens_out": round(statistics.mean(r["tokens_out"] for r in done)) if done else None,
        },
        "targets": {"p95_latency_s": TARGET_P95_SECONDS},
        "passed": {"p95_latency_s": p95 is not None and p95 <= TARGET_P95_SECONDS},
        "statuses": dict(statuses),
        "cost_note": "flat per-token rate from services/tracing.py, not per-model pricing",
        "case_results": results,
    }
    _RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = _RESULTS_DIR / f"eval_e2e_{summary['timestamp'][:10]}.json"
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    m = summary["metrics"]
    print(f"\nResults written to {out}")
    print(f"p95 latency {m['p95_latency_s']}s (target <= {TARGET_P95_SECONDS:.0f}s), "
          f"median {m['median_latency_s']}s, max {m['max_latency_s']}s")
    print(f"mean cost ${m['mean_cost_usd']} / case; tokens in {m['mean_tokens_in']}, "
          f"out {m['mean_tokens_out']}; statuses {dict(statuses)}")
    return 0 if summary["passed"]["p95_latency_s"] else 1


if __name__ == "__main__":
    sys.exit(main())
