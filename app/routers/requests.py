"""Climate data request endpoints."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import secrets
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request

from app.models.schemas import ClimateDataRequest, ClimateDataRequestResponse
from app.services.email import SMTPConfigurationError, send_data_request_confirmation

logger = logging.getLogger(__name__)

router = APIRouter()

DEFAULT_REQUESTS_PATH = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "requests"
    / "climate_data_requests.jsonl"
)


def _requests_path() -> Path:
    return Path(os.getenv("CLIMATE_REQUESTS_PATH", str(DEFAULT_REQUESTS_PATH)))


# Each accepted request sends an email from the GMet account to an address the
# caller chooses, so cap how often one client can do it. The window is kept per
# process; with N workers a client gets at most N times the limit.
RATE_LIMIT_MAX = int(os.getenv("CLIMATE_REQUESTS_RATE_LIMIT", "5"))
RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("CLIMATE_REQUESTS_RATE_WINDOW_SECONDS", "3600"))
_recent_by_client: dict[str, deque[float]] = {}
_rate_lock = threading.Lock()


def _client_key(request: Request) -> str:
    # Behind nginx the socket peer is the proxy; nginx sets X-Real-IP.
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _allow_request(client: str, now: float | None = None) -> bool:
    now = time.monotonic() if now is None else now
    cutoff = now - RATE_LIMIT_WINDOW_SECONDS
    with _rate_lock:
        hits = _recent_by_client.setdefault(client, deque())
        while hits and hits[0] <= cutoff:
            hits.popleft()
        if len(hits) >= RATE_LIMIT_MAX:
            return False
        hits.append(now)
        # Drop idle clients so the table cannot grow without bound.
        if len(_recent_by_client) > 10_000:
            for key in [k for k, v in _recent_by_client.items() if not v or v[-1] <= cutoff]:
                del _recent_by_client[key]
        return True


def _generate_request_id(submitted_at: datetime) -> str:
    date_part = submitted_at.strftime("%Y%m%d")
    random_part = secrets.token_hex(3).upper()
    return f"CDR-{date_part}-{random_part}"


def _append_request(record: dict) -> None:
    path = _requests_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=True) + "\n")


@router.post("", response_model=ClimateDataRequestResponse)
async def create_climate_data_request(payload: ClimateDataRequest, request: Request):
    submitted_at = datetime.now(timezone.utc)
    request_id = _generate_request_id(submitted_at)

    if payload.website:
        # A bot filled the hidden field. Answer like a success so it learns
        # nothing, but store nothing and send no email.
        logger.info("Dropped climate data request caught by the honeypot")
        return ClimateDataRequestResponse(
            request_id=request_id,
            submitted_at=submitted_at.isoformat(),
            status="received",
            email_status="sent",
            warning=None,
        )

    if not _allow_request(_client_key(request)):
        raise HTTPException(
            status_code=429,
            detail="Too many requests from this connection. Please try again later.",
        )
    record = {
        "request_id": request_id,
        "submitted_at": submitted_at.isoformat(),
        **payload.model_dump(),
    }

    try:
        _append_request(record)
    except OSError as exc:
        raise HTTPException(
            status_code=500,
            detail="Unable to save climate data request",
        ) from exc

    warning = None
    email_status = "sent"
    try:
        # smtplib blocks for up to its timeout per step; keep that off the event loop.
        await asyncio.to_thread(send_data_request_confirmation, record)
    except SMTPConfigurationError:
        # A server without SMTP configured is a normal state, not a fault.
        logger.info("Confirmation email skipped for %s: SMTP is not configured", request_id)
        email_status = "not_configured"
        warning = (
            "Request saved. Confirmation email delivery is not configured "
            "for this server yet."
        )
    except Exception:  # noqa: BLE001 - delivery failure is non-fatal here.
        # Log the reason: without this a bad SMTP credential fails invisibly,
        # because the caller still gets a 200 with the request saved.
        logger.warning("Confirmation email failed for %s", request_id, exc_info=True)
        email_status = "failed"
        warning = (
            "Request saved. Confirmation email could not be sent right now. "
            "Keep your Request ID for follow-up."
        )

    return ClimateDataRequestResponse(
        request_id=request_id,
        submitted_at=record["submitted_at"],
        status="received",
        email_status=email_status,
        warning=warning,
    )
