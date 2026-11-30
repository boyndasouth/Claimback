"""Intake agent (SPEC §5, agent 2): case creation.

Intake has no model call: it turns a create request (from the web UI's
``POST /api/cases`` or Orchestrate's ``/tools/case_create``) into a ``Case``
row. It is still one of the 13 agents, so it records an ``intake`` AgentRun
with its real latency and zero tokens, and shows up first on the trace.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CaseStatus
from db.models import AgentRun, Case

logger = logging.getLogger(__name__)

INTAKE_AGENT = "intake"


async def create_case(session: AsyncSession, user_id: str, source: str) -> str:
    """Insert a new case, record the Intake agent run for it, return the case id.

    The case starts in ``CaseStatus.CREATED``. *source* says which entry point
    created it (``"api"`` or ``"orchestrate"``). A failure to record the trace
    row is logged and never fails case creation.
    """
    started_at = datetime.now(UTC)
    start = time.monotonic()
    case_id = str(uuid.uuid4())
    session.add(Case(id=case_id, user_id=user_id, status=CaseStatus.CREATED))
    await session.commit()
    latency_ms = int((time.monotonic() - start) * 1000)

    try:
        session.add(
            AgentRun(
                id=str(uuid.uuid4()),
                case_id=case_id,
                agent=INTAKE_AGENT,
                # Hash only the entry point: user_id is an identifier and the
                # hash is shown on the trace page.
                input_hash=hashlib.sha256(
                    json.dumps({"source": source}).encode()
                ).hexdigest()[:16],
                output={"case_id": case_id, "status": str(CaseStatus.CREATED), "source": source},
                tokens_in=0,
                tokens_out=0,
                latency_ms=latency_ms,
                cost_usd=0.0,
                trace_id=str(uuid.uuid4()),
                started_at=started_at,
            )
        )
        await session.commit()
    except Exception as exc:  # tracing must not block intake
        logger.warning("Failed to record intake run for case %s: %s", case_id, exc)
        await session.rollback()
    return case_id
