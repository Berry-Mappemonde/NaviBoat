import asyncio
import json
import os
import re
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
from app.client_ip import client_address
from app.config import settings
from app.models.agent import AgentQuota
from app.publisher_quota import quota_response

router = APIRouter(prefix="/agent", tags=["agent"])
MAX_BODY_BYTES = 64 * 1024
MAX_PROVIDER_BYTES = 256 * 1024
MAX_OUTPUT_TOKENS = 768
OFFER_ID = re.compile(
    r"\b(offer-[\w:-]+|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})\b", re.I | re.ASCII
)
PEER_REQUESTS = {
    "naviguide_partner": ("naviguide", "Read the published Berry-Mappemonde expedition summary."),
    "blue_intelligence_partner": (
        "blue intelligence",
        "Read the public exclusive economic zones for Martinique.",
    ),
}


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


def tool_result(message: ModelMessage) -> dict[str, Any]:
    try:
        data = json.loads(message.content or "")
    except (ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def offline_result(message: ModelMessage) -> str:
    prefix = "Offline assistant"
    data = tool_result(message)
    if data.get("status") == "cancelled":
        return f"{prefix} · You cancelled the action."
    nested = data.get("text")
    if isinstance(nested, str):
        return nested[:6000]
    value = data.get("result")
    if not isinstance(value, dict):
        return f"{prefix} · {(message.content or 'No readable tool result.')[:600]}"
    if value.get("ok") is False:
        return f"{prefix} · {str(value.get('reason', 'The site refused the request.'))[:450]}"
    if value.get("simulation") is True and value.get("status") == "confirmed":
        return f"{prefix} · Demo booking receipt {value.get('booking_id')}. No payment."
    prices = {"base_amount_cents", "psp_fee_cents", "total_amount_cents"}
    if (
        message.name == "website_quote_price"
        and value.get("naviboat_fee_cents") == 1
        and prices <= value.keys()
    ):
        return (
            f"{prefix} · {value['base_amount_cents']} EUR cents + "
            f"{value['psp_fee_cents']} EUR cents estimated PSP fee + EUR 0.01 NaviBoat fee. "
            f"Total {value['total_amount_cents']} EUR cents."
        )
    if message.name == "website_get_voyage_summary" and isinstance(
        value.get("officialTotalNm"), (int, float)
    ):
        return (
            f"{prefix} · NAVIGUIDE · {value['officialTotalNm']:,} nm, "
            f"departure {value.get('officialDeparture', 'unavailable')}."
        )
    if isinstance(value.get("offers"), list):
        rows = [
            f"{item['title']} ({item['id']})"
            for item in value["offers"]
            if isinstance(item, dict) and "title" in item and "id" in item
        ]
    elif isinstance(value.get("legs"), list):
        rows = [
            f"Leg {leg['leg_index'] + 1}: {leg['origin_port_id']} → {leg['dest_port_id']}"
            for leg in value["legs"]
            if isinstance(leg, dict)
            and isinstance(leg.get("leg_index"), int)
            and {"origin_port_id", "dest_port_id"} <= leg.keys()
        ]
    else:
        return f"{prefix} · {json.dumps(value, ensure_ascii=False)[:2800]}"
    return f"{prefix} · data returned by NaviBoat:\n" + (
        "\n".join(rows)[:5500] or "No matching records."
    )


def offline_offer_step(
    messages: list[ModelMessage], available: set[str], prompt: str, tail: ModelMessage
) -> dict[str, Any] | None:
    match = OFFER_ID.search(prompt)
    if not match:
        return None
    offer_id = match[0]
    text = prompt.lower()
    reserve = text.startswith("reserve demo ")
    seats = re.search(r"\bfor (\d{1,9}) (?:seats?|berths?)\b", text, re.ASCII)
    count = int(seats[1]) if seats else 1
    if count < 1:
        return {"content": "Enter a positive seat count."}
    args: dict[str, str | int] = {"offer_id": offer_id}

    if tail.role == "user" and text.startswith("quote ") and "website_quote_price" in available:
        return tool_call("website_quote_price", {**args, "seats_requested": count})
    if tail.role == "user" and "website_get_offer" in available:
        return tool_call("website_get_offer", args)
    if tail.name == "website_get_offer" and tool_result(tail).get("status") == "succeeded":
        if text.startswith("check compliance ") and "website_check_compliance" in available:
            return tool_call("website_check_compliance", args)
        if (reserve or text.startswith("quote ")) and "website_quote_price" in available:
            return tool_call("website_quote_price", {**args, "seats_requested": count})
    if not (reserve and tail.name == "website_quote_price" and "website_reserve_demo" in available):
        return None

    quote = tool_result(tail).get("result")
    offer = next(
        (tool_result(item).get("result") for item in messages if item.name == "website_get_offer"),
        None,
    )
    if not isinstance(offer, dict) or offer.get("id") != offer_id or not offer.get("demo_eligible"):
        return {"content": "Select a NaviBoat demo offer before reserving."}
    legal_mode = offer.get("legal_mode")
    if legal_mode not in ("co_navigation", "commercial_charter") or not isinstance(quote, dict):
        return None
    if quote.get("legal_mode") != legal_mode:
        return None
    total = quote.get("total_amount_cents")
    if type(total) is not int or not 1 <= total <= 2**53 - 1:
        return None
    args.update(legal_mode=legal_mode, seats_requested=count, expected_total_amount_cents=total)
    if offer.get("offer_type") in ("bareboat", "skippered_charter"):
        dates = re.search(r"\bfrom (\d{4}-\d{2}-\d{2}) to (\d{4}-\d{2}-\d{2})\b", text)
        if dates is None:
            return {"content": "Add rental dates using from YYYY-MM-DD to YYYY-MM-DD."}
        args.update(start_date=dates[1], end_date=dates[2])
    return tool_call("website_reserve_demo", args)


def offline_completion(body: ModelRequest) -> dict[str, Any]:
    """Deterministic commands use the same site actions and approvals as the hosted model."""
    available = {tool.function.name for tool in body.tools}
    tail = body.messages[-1]
    turn = max((i for i, item in enumerate(body.messages) if item.role == "user"), default=0)
    prompt = (body.messages[turn].content or "").strip()
    text = prompt.lower()
    if text.startswith(("get offer ", "quote ", "reserve demo ", "check compliance ")):
        step = offline_offer_step(body.messages[turn:], available, prompt, tail)
        if step is not None:
            return step
        target = "compliance_specialist" if text.startswith("check ") else "offers_specialist"
        if tail.role == "user" and target in available and OFFER_ID.search(prompt):
            return tool_call(target, {"request": prompt})
    if tail.role == "tool":
        return {"content": offline_result(tail)}
    if text.startswith("ask "):
        for name, (label, question) in PEER_REQUESTS.items():
            if name in available and re.match(rf"ask {label}(?:\s|[.!?]|$)", text):
                return tool_call(name, {"request": question})
        return {"content": "Peer policy refused this destination. Choose a listed partner."}
    if "website_get_voyage_summary" in available and "expedition summary" in text:
        return tool_call("website_get_voyage_summary", {})
    if "website_list_zones" in available and "zones for martinique" in text:
        return tool_call("website_list_zones", {"q": "Martinique"})
    if text.startswith("read port "):
        if "voyages_specialist" in available:
            return tool_call("voyages_specialist", {"request": prompt})
        if "website_get_port_context" in available:
            return tool_call(
                "website_get_port_context", {"port_id": prompt.split(" ", 2)[2].strip()}
            )
    if text.startswith("list ") and any(word in text for word in ("voyage", "legs")):
        if "voyages_specialist" in available:
            return tool_call("voyages_specialist", {"request": prompt})
        if "website_list_voyage_legs" in available:
            return tool_call("website_list_voyage_legs", {})
    if text.startswith(("search ", "find offers")):
        if "offers_specialist" in available:
            return tool_call("offers_specialist", {"request": prompt})
        if "website_search_offers" in available:
            filters: dict[str, str | int] = {}
            if "mode a" in text:
                filters["legal_mode"] = "co_navigation"
            elif "mode b" in text:
                filters["legal_mode"] = "commercial_charter"
            for label, offer_type in (
                ("bareboat", "bareboat"),
                ("skippered", "skippered_charter"),
                ("cabin", "cabin"),
                ("leg", "voyage_leg"),
            ):
                if label in text:
                    filters["offer_type"] = offer_type
                    break
            return tool_call("website_search_offers", filters)
    return {
        "content": "Offline assistant. Try “Search offers”, “List voyage legs” or “Quote” "
        "followed by an offer ID."
    }


def tool_call(name: str, arguments: dict[str, str | int]) -> dict[str, Any]:
    return {
        "tool_calls": [
            {
                "id": f"offline_{name}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
        ]
    }


def publisher_key() -> str:
    """Server secret only. ``OTARI_API_KEY`` wins; the existing provider key is the alias."""
    otari = os.environ.get("OTARI_API_KEY", "").strip()
    if otari:
        return otari
    secret = settings.agent_provider_key
    if secret is None:
        return ""
    return secret.get_secret_value().strip()


def provider_chat_url() -> str:
    base = settings.agent_provider_url.strip().rstrip("/")
    suffix = "/chat/completions"
    if base.endswith(suffix):
        return base
    return f"{base}{suffix}"


async def provider_completion(payload: dict[str, Any], key: str) -> dict[str, Any]:
    chunks = bytearray()
    async with (
        asyncio.timeout(30),
        httpx.AsyncClient(follow_redirects=False) as client,
        client.stream(
            "POST",
            provider_chat_url(),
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
    address = client_address(request.scope)
    quota = await run_in_threadpool(reserve_quota, db, address, tokens, int(time.time()))
    if quota is not None:
        return quota_response(quota[1])

    key = publisher_key()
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
