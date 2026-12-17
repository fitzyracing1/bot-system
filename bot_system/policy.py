"""Policy and rules: who may talk to the bot, how often, and which actions are allowed, risky or refused.

SIMULATION ONLY.

The policy never decides *what* the bot wants to do; the bot's fixed command table does that.  The
policy decides whether the intended action may run now, must wait for the owner's yes, or is refused.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .bot import BROADCAST, BUY, DELETE_NOTES, SELL, Intent

ALLOW = "allow"
HOLD = "hold"
REFUSE = "refuse"


@dataclass
class PolicyConfig:
    allowed_users: Optional[Tuple[str, ...]] = None   # None = anyone may chat
    blocked_users: Tuple[str, ...] = ()
    blocked_words: Tuple[str, ...] = ("free crypto giveaway", "send me your password")
    user_rate_limit: int = 5            # messages per user per rate window
    user_rate_window: int = 10          # ticks
    risky_trade_value: int = 500        # a buy/sell worth this much or more needs approval (play money)
    max_trade_value: int = 5_000        # a buy/sell worth more than this is refused outright
    max_position: int = 100             # units the bot may hold
    max_notes: int = 20
    allow_broadcast: bool = True
    allow_delete: bool = True


@dataclass
class Decision:
    verdict: str                # allow | hold | refuse
    code: str                   # OK, NEEDS_APPROVAL, or a refusal code
    reason: str = ""


@dataclass
class Policy:
    cfg: PolicyConfig = field(default_factory=PolicyConfig)
    history: Dict[str, List[int]] = field(default_factory=dict)   # user -> ticks of recent messages

    # ---- who and how often -------------------------------------------------------------------
    def check_sender(self, sender: str, text: str, tick: int) -> Optional[Decision]:
        """Checks that apply to every chat message before the bot parses it.  None = passes."""
        if sender in self.cfg.blocked_users:
            return Decision(REFUSE, "BLOCKED_USER", f"{sender} is blocked")
        if self.cfg.allowed_users is not None and sender not in self.cfg.allowed_users:
            return Decision(REFUSE, "NOT_ALLOWED", f"{sender} is not on the allow list")
        low = (text or "").lower() if isinstance(text, str) else ""
        for w in self.cfg.blocked_words:
            if w in low:
                return Decision(REFUSE, "BLOCKED_CONTENT", f"message contains a blocked phrase")
        recent = [t for t in self.history.get(sender, []) if tick - t < self.cfg.user_rate_window]
        recent.append(tick)
        self.history[sender] = recent
        if len(recent) > self.cfg.user_rate_limit:
            return Decision(REFUSE, "RATE_LIMITED",
                            f"more than {self.cfg.user_rate_limit} messages in {self.cfg.user_rate_window} ticks")
        return None

    # ---- what the bot wants to do ------------------------------------------------------------
    def check_intent(self, intent: Intent, price: int, cash: int, position: int, notes: int) -> Decision:
        k = intent.kind
        if k in (BUY, SELL):
            qty = int(intent.args["qty"])  # type: ignore[arg-type]
            value = qty * price
            if value > self.cfg.max_trade_value:
                return Decision(REFUSE, "OVER_MAX_TRADE",
                                f"trade value {value} is over the maximum {self.cfg.max_trade_value}")
            if k == BUY and value > cash:
                return Decision(REFUSE, "INSUFFICIENT_CASH", f"needs {value}, cash is {cash}")
            if k == BUY and position + qty > self.cfg.max_position:
                return Decision(REFUSE, "POSITION_LIMIT",
                                f"position {position} + {qty} is over the limit {self.cfg.max_position}")
            if k == SELL and qty > position:
                return Decision(REFUSE, "INSUFFICIENT_POSITION", f"holds {position}, cannot sell {qty}")
            if value >= self.cfg.risky_trade_value:
                return Decision(HOLD, "NEEDS_APPROVAL", f"trade value {value} is at or over {self.cfg.risky_trade_value}")
            return Decision(ALLOW, "OK")
        if k == BROADCAST:
            if not self.cfg.allow_broadcast:
                return Decision(REFUSE, "BROADCAST_DISABLED", "broadcasts are turned off")
            return Decision(HOLD, "NEEDS_APPROVAL", "a broadcast reaches every user")
        if k == DELETE_NOTES:
            if not self.cfg.allow_delete:
                return Decision(REFUSE, "DELETE_DISABLED", "deleting notes is turned off")
            return Decision(HOLD, "NEEDS_APPROVAL", "deleting notes cannot be undone")
        if k == "note" and notes >= self.cfg.max_notes:
            return Decision(REFUSE, "NOTES_FULL", f"already has {notes} notes")
        return Decision(ALLOW, "OK")

    def recheck_execution(self, intent: Intent, price: int, cash: int, position: int) -> Decision:
        """Re-check a held trade right before it runs, because the price may have moved."""
        d = self.check_intent(intent, price, cash, position, 0)
        if d.verdict == HOLD:
            return Decision(ALLOW, "OK")
        return d
