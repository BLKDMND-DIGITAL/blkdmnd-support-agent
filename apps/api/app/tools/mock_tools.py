"""Mock tools. Pure functions with typed I/O; optional fault injection for resilience demos."""
import random
import uuid
from typing import Any, Literal

from pydantic import BaseModel

from .data import CUSTOMERS, REFUND_LIMITS


class ToolFailure(Exception):
    """Simulated downstream tool failure."""


class Identity(BaseModel):
    verified: bool
    customer_id: str | None = None
    name: str | None = None
    tier: Literal["basic", "pro", "enterprise"] | None = None
    contract: str | None = None
    reason: str | None = None


class RefundResult(BaseModel):
    approved: bool
    amount_usd: float
    limit_usd: float
    refund_id: str | None = None
    reason: str


class Ticket(BaseModel):
    ticket_id: str
    priority: Literal["low", "normal", "high"]
    summary: str
    customer_id: str | None
    reason: str


def _maybe_fail(rate: float) -> None:
    if rate > 0 and random.random() < rate:
        raise ToolFailure("simulated upstream tool failure")


def verify_identity(customer_id: str, pin: str, failure_rate: float = 0.0) -> Identity:
    _maybe_fail(failure_rate)
    c = CUSTOMERS.get(customer_id)
    if not c or c["pin"] != pin:
        return Identity(verified=False, reason="customer id / PIN mismatch")
    return Identity(verified=True, customer_id=customer_id, name=str(c["name"]),
                    tier=c["tier"], contract=str(c["contract"]))  # type: ignore[arg-type]


def issue_refund(identity: Identity, amount_usd: float, failure_rate: float = 0.0) -> RefundResult:
    _maybe_fail(failure_rate)
    if not identity.verified or identity.tier is None:
        return RefundResult(approved=False, amount_usd=amount_usd, limit_usd=0, reason="unverified")
    limit = REFUND_LIMITS[identity.tier]
    if identity.contract != "active":
        return RefundResult(approved=False, amount_usd=amount_usd, limit_usd=limit,
                            reason=f"contract status is {identity.contract}")
    if amount_usd > limit:
        return RefundResult(approved=False, amount_usd=amount_usd, limit_usd=limit,
                            reason="amount exceeds self-serve limit for tier")
    return RefundResult(approved=True, amount_usd=amount_usd, limit_usd=limit,
                        refund_id=f"RF-{uuid.uuid4().hex[:8].upper()}", reason="within policy")


def update_account(identity: Identity, field: str, value: str) -> dict[str, Any]:
    allowed = {"email", "name"}
    if not identity.verified or field not in allowed:
        return {"updated": False, "reason": "not allowed"}
    return {"updated": True, "field": field, "value": value}


def create_escalation_ticket(summary: str, reason: str, customer_id: str | None = None,
                             priority: Literal["low", "normal", "high"] = "normal") -> Ticket:
    return Ticket(ticket_id=f"ESC-{uuid.uuid4().hex[:6].upper()}", priority=priority,
                  summary=summary[:280], customer_id=customer_id, reason=reason)
