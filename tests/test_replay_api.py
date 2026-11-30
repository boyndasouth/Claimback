"""Replay mode (§13) serves the committed recorded fixtures without watsonx."""
from __future__ import annotations

import json
import pathlib

import pytest

_REPLAY_DIR = pathlib.Path(__file__).resolve().parent.parent / "replay"
_FIXTURES = sorted(_REPLAY_DIR.glob("*.json"))


@pytest.fixture
def client(monkeypatch):  # type: ignore[no-untyped-def]
    for var in ("WATSONX_API_KEY", "WATSONX_PROJECT_ID", "WATSONX_URL"):
        monkeypatch.delenv(var, raising=False)
    from app.main import app
    from fastapi.testclient import TestClient

    return TestClient(app)


def test_committed_fixtures_are_recorded_runs() -> None:
    """Fixtures are real recordings: named by case UUID, drafted, traced."""
    assert len(_FIXTURES) >= 5
    categories = set()
    for path in _FIXTURES:
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["case"]["case_id"] == path.stem
        assert not path.stem.startswith("replay-sample-")
        assert data["draft"] and data["draft"]["body_markdown"]
        assert data["draft"]["citations"], "recorded drafts carry their citations"
        assert len(data["trace"]["agents"]) >= 10
        assert data["events"][-1]["status"] in ("AWAITING_APPROVAL", "READY_TO_SEND")
        categories.add(data["case"]["category"])
    assert len(categories) >= 4, "fixtures should cover a mix of denial categories"


def test_replay_list_and_get_without_watsonx(client) -> None:  # type: ignore[no-untyped-def]
    listing = client.get("/api/replay/")
    assert listing.status_code == 200
    body = listing.json()
    assert body["cases"] == [p.stem for p in _FIXTURES]
    assert [d["case_id"] for d in body["details"]] == body["cases"]
    assert all(d["category"] for d in body["details"])

    case_id = body["cases"][0]
    fixture = client.get(f"/api/replay/{case_id}")
    assert fixture.status_code == 200
    assert set(fixture.json()) >= {"case", "trace", "summary", "draft", "events"}

    assert client.get("/api/replay/does-not-exist").status_code == 404
