"""Cases escalated before drafting explain why instead of a raw 404 (§19)."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock


def _run(agent: str, output: dict) -> SimpleNamespace:
    return SimpleNamespace(agent=agent, output=output)


def _session_returning(runs: list[SimpleNamespace]) -> MagicMock:
    result = MagicMock()
    result.scalars.return_value.all.return_value = runs
    session = MagicMock()
    session.execute = AsyncMock(return_value=result)
    return session


def test_display_error_drops_echoed_input_and_docs_link() -> None:
    from app.api import _display_error

    raw = (
        "1 validation error for ExtractedClaim\nbilled_amount\n"
        "  Input should be a valid decimal [type=decimal_parsing, "
        "input_value='Jane Doe, 12 Elm St', input_type=str]\n"
        "    For further information visit https://errors.pydantic.dev/2.14/v/decimal_parsing"
    )
    out = _display_error(raw)
    assert "Jane Doe" not in out
    assert "input_value" not in out
    assert "errors.pydantic.dev" not in out
    assert out.endswith("[type=decimal_parsing]")


def test_display_error_truncates_long_errors() -> None:
    from app.api import _MAX_ERROR_CHARS, _display_error

    out = _display_error("x" * 2000)
    assert len(out) == _MAX_ERROR_CHARS
    assert out.endswith("…")


async def test_find_escalation_names_last_failed_agent() -> None:
    from app.api import _find_escalation

    session = _session_returning([
        _run("intake", {"case_id": "c1"}),
        _run("document_extractor", {"error": "could not parse the letter"}),
    ])
    esc = await _find_escalation("c1", session)
    assert esc.agent == "document_extractor"
    assert esc.error == "could not parse the letter"


async def test_find_escalation_without_traced_error() -> None:
    from app.api import _find_escalation

    esc = await _find_escalation("c1", _session_returning([_run("intake", {})]))
    assert esc.agent is None and esc.error is None
