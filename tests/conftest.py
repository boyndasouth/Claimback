"""pytest configuration."""
from __future__ import annotations

import pathlib
import sys

import pytest

# Import the backend from this checkout. Without this, a test file that doesn't
# add the path itself can pick up another checkout's backend through an
# editable install (e.g. when running tests from a git worktree).
_BACKEND = str(pathlib.Path(__file__).resolve().parent.parent / "backend")
if sys.path[:1] != [_BACKEND]:
    sys.path.insert(0, _BACKEND)


# Make all async tests run automatically with asyncio — equivalent to
# asyncio_mode = "auto" in pytest.ini (required for pytest-asyncio).
def pytest_collection_modifyitems(items):  # type: ignore[no-untyped-def]
    for item in items:
        if isinstance(item, pytest.Function) and item.get_closest_marker("asyncio") is None:
            if hasattr(item.obj, "__wrapped__") or getattr(item.obj, "_is_coroutine", None) is not None:
                item.add_marker(pytest.mark.asyncio)
