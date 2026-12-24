from __future__ import annotations

from dataclasses import dataclass
from threading import Lock
from typing import Any

from sqlalchemy.orm import Session

from app.agents.tools.registry import ToolContext
from app.services.llm.router import LLMRouter, get_llm_router


@dataclass
class AgentRuntime:
    db: Session
    organization_id: str
    user_id: str
    role: str
    workflow_id: str
    llm_router: LLMRouter
    tool_ctx: ToolContext


_REGISTRY: dict[str, AgentRuntime] = {}
_LOCK = Lock()


def bind_runtime(
    *,
    db: Session,
    organization_id: str,
    user_id: str,
    role: str,
    workflow_id: str,
    llm_router: LLMRouter | None = None,
) -> AgentRuntime:
    router = llm_router or get_llm_router()
    rt = AgentRuntime(
        db=db,
        organization_id=organization_id,
        user_id=user_id,
        role=role,
        workflow_id=workflow_id,
        llm_router=router,
        tool_ctx=ToolContext(
            db=db,
            organization_id=organization_id,
            user_id=user_id,
            role=role,
            workflow_id=workflow_id,
        ),
    )
    with _LOCK:
        _REGISTRY[workflow_id] = rt
    return rt


def get_runtime(workflow_id: str) -> AgentRuntime:
    with _LOCK:
        rt = _REGISTRY.get(workflow_id)
    if rt is None:
        raise RuntimeError(f"Agent runtime not bound for workflow_id={workflow_id}")
    return rt


def unbind_runtime(workflow_id: str) -> None:
    with _LOCK:
        _REGISTRY.pop(workflow_id, None)


def parse_json_safely(raw: str) -> Any:
    import json
    import re

    cleaned = re.sub(r"^```(?:json)?\s*", "", raw.strip())
    cleaned = re.sub(r"\s*```$", "", cleaned)
    for opener, _closer in (("{", "}"), ("[", "]")):
        if cleaned.startswith(opener):
            try:
                return json.loads(cleaned)
            except json.JSONDecodeError:
                pass
    arr_s, arr_e = cleaned.find("["), cleaned.rfind("]")
    obj_s, obj_e = cleaned.find("{"), cleaned.rfind("}")
    if arr_s != -1 and arr_e > arr_s and (obj_s == -1 or arr_s < obj_s):
        return json.loads(cleaned[arr_s : arr_e + 1])
    if obj_s != -1 and obj_e > obj_s:
        return json.loads(cleaned[obj_s : obj_e + 1])
    raise ValueError("No valid JSON found in model response.")
