import asyncio
import json
import time
from hashlib import sha256
from typing import Any, Literal

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import and_, delete
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from app.api.deps import DbSession
from app.config import settings
from app.models.agent import AgentQuota

router = APIRouter(prefix="/agent", tags=["agent"])
MAX_BODY_BYTES = 64 * 1024
MAX_PROVIDER_BYTES = 256 * 1024
MAX_OUTPUT_TOKENS = 768


class FunctionArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    arguments: str


class FunctionCall(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    type: Literal["function"]
    function: FunctionArguments
    extra_content: dict[str, Any] | None = None


class ModelMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["system", "user", "assistant", "tool"]
    content: str | None
    tool_calls: list[FunctionCall] | None = None
    tool_call_id: str | None = None
    name: str | None = None


class FunctionSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    description: str | None = None
    parameters: dict[str, Any]


class ModelTool(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["function"]
    function: FunctionSchema


class ModelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str = Field(min_length=1, max_length=120)
    messages: list[ModelMessage] = Field(min_length=1, max_length=64)
    tools: list[ModelTool] = Field(default_factory=list, max_length=32)
    tool_choice: Literal["auto"] = "auto"
    stream: bool = True


def error(status: int, code: str, message: str, **details: Any) -> JSONResponse:
    headers = {"Cache-Control": "no-store"}
    if "retry_after_seconds" in details:
        headers["Retry-After"] = str(details["retry_after_seconds"])
    return JSONResponse({"error": {"code": code, "message": message, **details}}, status, headers)


def reserve_quota(db: Session, address: str, tokens: int, now: int) -> tuple[str, int] | None:
    day = (now // 86400 + 1) * 86400
    minute = (now // 60 + 1) * 60
    client = sha256(address.encode()).hexdigest()
    limits = (
        ("daily", "site", day, settings.agent_day_requests, settings.agent_day_tokens),
        (
            "ip_daily",
            f"day:{client}",
            day,
            settings.agent_ip_day_requests,
            settings.agent_ip_day_tokens,
        ),
        ("ip_minute", f"min:{client}", minute, settings.agent_ip_minute_requests, None),
    )
    insert = postgres_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    # Reserve once per attempt, in a fixed order, across workers and process restarts.
    # A rejected request rolls back all its reservations.
    for scope, key, expires, max_requests, max_tokens in limits:
        if max_tokens is not None and tokens > max_tokens:
            db.rollback()
            return scope, expires - now
        conditions = [AgentQuota.requests < max_requests]
        if max_tokens is not None:
            conditions.append(AgentQuota.tokens <= max_tokens - tokens)
        claimed = db.execute(
            insert(AgentQuota)
            .values(bucket=key, expires_at=expires, requests=1, tokens=tokens)
            .on_conflict_do_update(
                index_elements=[AgentQuota.bucket, AgentQuota.expires_at],
                set_={"requests": AgentQuota.requests + 1, "tokens": AgentQuota.tokens + tokens},
                where=and_(*conditions),
            )
            .returning(AgentQuota.requests)
        ).scalar_one_or_none()
        if claimed is None:
            db.rollback()
            return scope, expires - now
    db.execute(delete(AgentQuota).where(AgentQuota.expires_at <= now))
    db.commit()
    return None


def offline_result(content: object) -> str:
    prefix = "Offline assistant · data returned by NaviBoat:"
    if not isinstance(content, str):
        return f"{prefix} No readable tool result."
    try:
        data = json.loads(content)
    except ValueError:
        return f"{prefix} {content[:600]}"
    if not isinstance(data, dict):
        return f"{prefix} No readable tool result."
    nested = data.get("text")
    if isinstance(nested, str):
        return nested[:6000]
    value = data.get("result")
    if not isinstance(value, dict):
        return f"{prefix} No readable tool result."
    if isinstance(value.get("offers"), list):
        rows = [
            f"{item['title']} ({item['id']})"
            for item in value["offers"]
            if isinstance(item, dict) and "title" in item and "id" in item
        ]
    elif isinstance(value.get("legs"), list):
        rows = [
            f"Leg {leg['leg_index']}: {leg['origin_port_id']} → {leg['dest_port_id']}"
            for leg in value["legs"]
            if isinstance(leg, dict)
            and {"leg_index", "origin_port_id", "dest_port_id"} <= leg.keys()
        ]
    else:
        return f"{prefix} {str(value.get('reason', 'No matching record.'))[:600]}"
    return f"{prefix}\n" + ("\n".join(rows)[:5500] or "No matching records.")


def offline_completion(body: ModelRequest) -> dict[str, Any]:
    """A small deterministic local demo. Facts still come from registered read tools."""
    available = {tool.function.name for tool in body.tools}
    tail = body.messages[-1]
    if tail.role == "tool":
        return {"content": offline_result(tail.content)}
    text = (tail.content or "").lower()
    target = "voyages_specialist" if "voyage" in text or "legs" in text else "offers_specialist"
    if target in available:
        return tool_call(target, {"request": tail.content or ""})
    if "website_list_voyage_legs" in available and target == "voyages_specialist":
        return tool_call("website_list_voyage_legs", {})
    if "website_search_offers" in available and any(word in text for word in ("offer", "search")):
        filters = {}
        if "mode a" in text:
            filters["legal_mode"] = "co_navigation"
        elif "mode b" in text:
            filters["legal_mode"] = "commercial_charter"
        return tool_call("website_search_offers", filters)
    return {
        "content": "Offline assistant. Try “Search offers” or “List voyage legs”. "
        "Use AI model settings for other requests."
    }


def tool_call(name: str, arguments: dict[str, str]) -> dict[str, Any]:
    return {
        "tool_calls": [
            {
                "id": f"offline_{name}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
        ]
    }


async def provider_completion(payload: dict[str, Any], key: str) -> dict[str, Any]:
    chunks = bytearray()
    async with (
        asyncio.timeout(30),
        httpx.AsyncClient(follow_redirects=False) as client,
        client.stream(
            "POST",
            settings.agent_provider_url,
            headers={"Authorization": f"Bearer {key}"},
            json=payload,
        ) as upstream,
    ):
        upstream.raise_for_status()
        async for chunk in upstream.aiter_bytes():
            chunks.extend(chunk)
            if len(chunks) > MAX_PROVIDER_BYTES:
                raise ValueError("Provider response exceeded its size limit.")
    result = json.loads(chunks)
    choice = result["choices"][0]
    message = choice["message"]
    finish = choice["finish_reason"]
    if not isinstance(message, dict) or key in json.dumps(choice, ensure_ascii=False):
        raise ValueError("Invalid provider response.")
    content = message.get("content")
    calls = message.get("tool_calls")
    if (
        (content is not None and not isinstance(content, str))
        or (calls is not None and not isinstance(calls, list))
        or (content is None and not calls)
        or not isinstance(finish, str)
    ):
        raise ValueError("Provider supplied no usable completion.")
    normalized: dict[str, Any] = {"content": content}
    if calls:
        normalized["tool_calls"] = [
            {
                "id": call["id"],
                "type": "function",
                "function": {
                    "name": call["function"]["name"],
                    "arguments": call["function"]["arguments"],
                },
                **({"extra_content": call["extra_content"]} if "extra_content" in call else {}),
            }
            for call in calls
        ]
    return {"message": normalized, "finish_reason": finish}


@router.post("/llm")
@router.post("/llm/chat/completions", include_in_schema=False)
async def agent_llm(request: Request, db: DbSession) -> Response:
    if "authorization" in request.headers or "x-api-key" in request.headers:
        return error(400, "publisher_only", "Use the BYOK router for visitor credentials.")
    raw = bytearray()
    try:
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > MAX_BODY_BYTES:
                return error(413, "request_too_large", "The assistant request is too large.")
        body = ModelRequest.model_validate_json(raw)
    except (ValidationError, ClientDisconnect):
        return error(400, "invalid_request", "Supply a valid assistant completion request.")
    # UTF-8 JSON byte count with protocol framing headroom is a conservative input
    # reservation for the configured byte-tokenized model. Reserve the full output cap.
    payload = {
        "model": settings.agent_provider_model,
        "messages": [message.model_dump(exclude_unset=True) for message in body.messages],
        "stream": False,
        "max_tokens": MAX_OUTPUT_TOKENS,
    }
    if body.tools:
        payload.update(
            tools=[tool.model_dump(exclude_unset=True) for tool in body.tools], tool_choice="auto"
        )
    try:
        serialized = json.dumps(payload, allow_nan=False, ensure_ascii=False).encode()
    except (UnicodeError, ValueError, RecursionError):
        return error(400, "invalid_request", "Supply a valid assistant completion request.")
    tokens = len(serialized) + 1024 + MAX_OUTPUT_TOKENS
    address = request.client.host if request.client else "unknown"
    quota = await run_in_threadpool(reserve_quota, db, address, tokens, int(time.time()))
    if quota is not None:
        scope, retry = quota
        return error(
            429,
            "quota_exceeded",
            "NaviBoat has reached its assistant usage limit.",
            scope=scope,
            retry_after_seconds=retry,
        )

    key = settings.agent_provider_key.get_secret_value() if settings.agent_provider_key else ""
    if key:
        try:
            choice = await provider_completion(payload, key)
        except (httpx.HTTPError, TimeoutError, ValueError, TypeError, KeyError, IndexError):
            return error(502, "upstream_unavailable", "NaviBoat’s AI provider is unavailable.")
    else:
        message = offline_completion(body)
        choice = {
            "message": message,
            "finish_reason": "tool_calls" if "tool_calls" in message else "stop",
        }

    message = choice["message"]
    completion = {
        "index": 0,
        "finish_reason": choice.get("finish_reason"),
    }
    headers = {"Cache-Control": "no-store"}
    if not key:
        headers["X-Nsdeploy-LLM-Route"] = "mock"
    if body.stream:
        delta = {name: message[name] for name in ("content", "tool_calls") if name in message}
        if delta.get("tool_calls"):
            delta["tool_calls"] = [
                dict(call, index=index) for index, call in enumerate(delta["tool_calls"])
            ]
        result = {
            "model": settings.agent_provider_model,
            "choices": [dict(completion, delta=delta)],
        }
        return Response(
            f"data: {json.dumps(result)}\n\ndata: [DONE]\n\n",
            media_type="text/event-stream",
            headers=headers,
        )
    result = {
        "model": settings.agent_provider_model,
        "choices": [dict(completion, message={**message, "role": "assistant"})],
    }
    return JSONResponse(result, headers=headers)
