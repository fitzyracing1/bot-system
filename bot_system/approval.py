"""Approval gate: risky actions wait here for the owner's yes or no.

SIMULATION ONLY.

A held action does nothing until the operator approves it.  A no rejects it.  No answer within
``timeout`` ticks counts as a no (the hold expires).  Each hold can be answered once, and only by the
operator console.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .bot import Intent

PENDING = "pending"
APPROVED = "approved"
DENIED = "denied"
EXPIRED = "expired"
CANCELLED = "cancelled"
FAILED = "failed"


@dataclass
class Hold:
    id: str
    tick: int
    sender: str
    intent: Intent
    summary: str
    reason: str
    expires: int
    status: str = PENDING
    decided_at: Optional[int] = None
    outcome: str = ""

    def to_dict(self) -> dict:
        return {"id": self.id, "tick": self.tick, "sender": self.sender, "summary": self.summary,
                "reason": self.reason, "expires": self.expires, "status": self.status,
                "decided_at": self.decided_at, "outcome": self.outcome}


@dataclass
class ApprovalGate:
    timeout: int = 10
    holds: Dict[str, Hold] = field(default_factory=dict)
    order: List[str] = field(default_factory=list)

    def open(self, tick: int, sender: str, intent: Intent, summary: str, reason: str) -> Hold:
        hid = f"A{len(self.order) + 1}"
        h = Hold(hid, tick, sender, intent, summary, reason, tick + self.timeout)
        self.holds[hid] = h
        self.order.append(hid)
        return h

    def pending(self) -> List[Hold]:
        return [self.holds[i] for i in self.order if self.holds[i].status == PENDING]

    def due(self, tick: int) -> List[Hold]:
        return [h for h in self.pending() if h.expires <= tick]

    def statuses(self) -> Dict[str, str]:
        return {i: self.holds[i].status for i in self.order}
