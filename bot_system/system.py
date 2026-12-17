"""The system layer: a system that runs on a command-driven bot.

SIMULATION ONLY.  Offline, deterministic, no network, no chat platform, no real money.

Pipeline for every chat message:

    input (sensing)  ->  kill switch  ->  policy: who / how often / blocked content
      ->  the bot parses the command into an intent  ->  policy: allow / hold / refuse
      ->  safe mode (health DEGRADED)  ->  approval gate for risky actions  ->  act  ->  reply

Every input, decision, hold, approval, action, refusal, health change and kill-switch change goes to a
hash-chained audit log.  A simulated clock ticks; the market price is a simulated input.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .approval import (APPROVED, CANCELLED, DENIED, EXPIRED, FAILED, PENDING, ApprovalGate, Hold)
from .audit import AuditLog
from .bot import (BROADCAST, BUY, DELETE_NOTES, HELP_TEXT, NOTE, REPLY, SELL, TASK, Intent, parse_chat,
                   parse_operator)
from .health import CRITICAL, DEGRADED, OK, STOPPED, HealthConfig, HealthMonitor
from .policy import ALLOW, HOLD, REFUSE, Policy, PolicyConfig

READ_ONLY = (REPLY,)          # intents allowed in safe mode


@dataclass
class SystemConfig:
    policy: PolicyConfig = field(default_factory=PolicyConfig)
    health: HealthConfig = field(default_factory=HealthConfig)
    approval_timeout: int = 10
    start_cash: int = 10_000
    start_price: int = 100
    auto_kill_on_critical: bool = True


@dataclass
class Result:
    tick: int
    source: str
    sender: str
    text: str
    code: str
    reply: str = ""
    hold: Optional[str] = None

    def to_dict(self) -> dict:
        return {"tick": self.tick, "source": self.source, "sender": self.sender, "text": self.text,
                "code": self.code, "reply": self.reply, "hold": self.hold}


class BotSystem:
    def __init__(self, config: Optional[SystemConfig] = None):
        self.cfg = config or SystemConfig()
        self.audit = AuditLog()
        self.policy = Policy(self.cfg.policy)
        self.health = HealthMonitor(self.cfg.health)
        self.gate = ApprovalGate(self.cfg.approval_timeout)
        self.tick = 0
        self.killed = False
        self.kill_reason = ""
        self.price = self.cfg.start_price
        self.cash = self.cfg.start_cash
        self.position = 0
        self.start_value = self.cfg.start_cash
        self.notes: List[str] = []
        self.users: List[str] = []
        self.replies: List[dict] = []
        self.broadcasts: List[str] = []
        self.trades: List[dict] = []
        self.results: List[Result] = []
        self.health_history: List[str] = [OK]
        self.audit.append(0, "start", {"cash": self.cash, "price": self.price})

    # ---- clock ---------------------------------------------------------------------------------
    def advance(self, tick: int) -> None:
        """Move the clock forward to ``tick``, expiring holds and re-checking health on the way."""
        if tick < self.tick:
            raise ValueError(f"time cannot go backwards: {tick} < {self.tick}")
        while self.tick < tick:
            self.tick += 1
            self._expire_holds()
            self._check_health()

    def _expire_holds(self) -> None:
        for h in self.gate.due(self.tick):
            h.status = EXPIRED
            h.decided_at = self.tick
            h.outcome = "no answer counts as no"
            self.audit.append(self.tick, "approval_expired", {"hold": h.id, "summary": h.summary})
            self._reply(h.sender, f"{h.id} expired without an answer, so {h.summary} was not done")

    def _check_health(self) -> None:
        state, reason = self.health.evaluate(self.tick, self.killed)
        if reason is not None:
            self.health_history.append(state)
            self.audit.append(self.tick, "health", {"state": state, "reason": reason})
        if state == CRITICAL and not self.killed and self.cfg.auto_kill_on_critical:
            self._kill("health critical: " + (reason or "flood"), by="health")

    # ---- helpers -------------------------------------------------------------------------------
    def _reply(self, to: str, text: str) -> None:
        self.replies.append({"tick": self.tick, "to": to, "text": text})

    def _kill(self, reason: str, by: str) -> None:
        self.killed = True
        self.kill_reason = reason
        cancelled = []
        for h in self.gate.pending():
            h.status = CANCELLED
            h.decided_at = self.tick
            h.outcome = "kill switch"
            cancelled.append(h.id)
        self.audit.append(self.tick, "kill", {"by": by, "reason": reason, "cancelled": cancelled})
        self._check_health()

    def value(self) -> int:
        return self.cash + self.position * self.price

    # ---- market input --------------------------------------------------------------------------
    def set_price(self, tick: int, price: int) -> Result:
        self.advance(tick)
        if not isinstance(price, int) or isinstance(price, bool) or price <= 0:
            self.audit.append(self.tick, "price_rejected", {"price": repr(price)})
            return self._record(Result(self.tick, "market", "market", str(price), "BAD_PRICE"))
        old = self.price
        self.price = price
        self.audit.append(self.tick, "price", {"from": old, "to": price})
        return self._record(Result(self.tick, "market", "market", str(price), "PRICE"))

    def _record(self, r: Result) -> Result:
        self.results.append(r)
        return r

    # ---- chat input ----------------------------------------------------------------------------
    def message(self, tick: int, sender: str, text: str) -> Result:
        self.advance(tick)
        self.health.on_message(self.tick)
        if sender not in self.users:
            self.users.append(sender)
        shown = text if isinstance(text, str) else repr(text)
        self.audit.append(self.tick, "input", {"sender": sender, "text": shown[:200]})

        def refuse(code: str, reply: str, error: bool = False) -> Result:
            self.health.on_refusal()
            if error:
                self.health.on_error(self.tick)
            self.audit.append(self.tick, "refused", {"sender": sender, "code": code})
            self._reply(sender, reply)
            self._check_health()
            return self._record(Result(self.tick, "chat", sender, shown, code, reply))

        self._check_health()
        if self.killed:
            return refuse("KILLED", "the bot is stopped")
        d = self.policy.check_sender(sender, text, self.tick)
        if d is not None:
            return refuse(d.code, f"refused: {d.reason}")
        intent = parse_chat(text)
        if not intent.valid:
            return refuse(intent.error_code, f"sorry: {intent.error}", error=True)
        self.audit.append(self.tick, "intent", {"sender": sender, "command": intent.command,
                                                 "kind": intent.kind, "args": intent.args})
        d = self.policy.check_intent(intent, self.price, self.cash, self.position, len(self.notes))
        if d.verdict == REFUSE:
            return refuse(d.code, f"refused: {d.reason}")
        changes_state = intent.kind not in READ_ONLY
        if self.health.safe_mode and changes_state:
            return refuse("SAFE_MODE", "the bot is in safe mode and only answers read-only commands")
        if d.verdict == HOLD:
            summary = self._summary(intent)
            h = self.gate.open(self.tick, sender, intent, summary, d.reason)
            self.audit.append(self.tick, "approval_requested", {"hold": h.id, "sender": sender,
                                                                "summary": summary, "reason": d.reason,
                                                                "expires": h.expires})
            reply = f"{h.id}: {summary} needs the owner's approval"
            self._reply(sender, reply)
            return self._record(Result(self.tick, "chat", sender, shown, "HELD", reply, h.id))
        code, reply = self._execute(intent, sender)
        self._reply(sender, reply)
        return self._record(Result(self.tick, "chat", sender, shown, code, reply))

    def _summary(self, intent: Intent) -> str:
        k = intent.kind
        if k in (BUY, SELL):
            qty = int(intent.args["qty"])  # type: ignore[arg-type]
            return f"{k} {qty} at {self.price} (value {qty * self.price})"
        if k == BROADCAST:
            return f"broadcast {intent.args['text']!r}"
        if k == DELETE_NOTES:
            return f"delete all {len(self.notes)} notes"
        return k

    def _execute(self, intent: Intent, sender: str, approved: Optional[str] = None) -> tuple:
        k = intent.kind
        detail: Dict[str, object] = {"sender": sender}
        if approved:
            detail["approved"] = approved
        if k == REPLY:
            if intent.command == "help":
                reply = HELP_TEXT
            elif intent.command == "echo":
                reply = str(intent.args["text"])
            elif intent.command == "price":
                reply = f"price {self.price}"
            elif intent.command == "notes":
                reply = "notes: " + (" | ".join(self.notes) if self.notes else "none")
            else:
                reply = self.status_text()
            code = "REPLIED"
        elif k == NOTE:
            self.notes.append(str(intent.args["text"]))
            reply, code = f"noted ({len(self.notes)})", "NOTED"
            detail["notes"] = len(self.notes)
        elif k == BUY:
            qty = int(intent.args["qty"])  # type: ignore[arg-type]
            cost = qty * self.price
            self.cash -= cost
            self.position += qty
            self.trades.append({"tick": self.tick, "side": "buy", "qty": qty, "price": self.price})
            reply, code = f"bought {qty} at {self.price}, cash {self.cash}, position {self.position}", "BOUGHT"
            detail.update(qty=qty, price=self.price, cash=self.cash, position=self.position)
        elif k == SELL:
            qty = int(intent.args["qty"])  # type: ignore[arg-type]
            self.cash += qty * self.price
            self.position -= qty
            self.trades.append({"tick": self.tick, "side": "sell", "qty": qty, "price": self.price})
            reply, code = f"sold {qty} at {self.price}, cash {self.cash}, position {self.position}", "SOLD"
            detail.update(qty=qty, price=self.price, cash=self.cash, position=self.position)
        elif k == BROADCAST:
            text = str(intent.args["text"])
            self.broadcasts.append(text)
            for u in self.users:
                self._reply(u, f"[broadcast] {text}")
            reply, code = f"broadcast sent to {len(self.users)} users", "BROADCAST"
            detail["text"] = text
        elif k == DELETE_NOTES:
            n = len(self.notes)
            self.notes = []
            reply, code = f"deleted {n} notes", "DELETED"
            detail["deleted"] = n
        elif k == TASK:
            t = intent.args["task"]
            if t == "ping":
                reply = "pong"
            else:
                reply = (f"report: cash {self.cash}, position {self.position}, value {self.value()}, "
                         f"trades {len(self.trades)}, notes {len(self.notes)}")
            code = "TASK_DONE"
            detail["task"] = t
        else:
            reply, code = "nothing to do", "NOOP"
        self.audit.append(self.tick, "action", dict(detail, kind=k, code=code))
        return code, reply

    def status_text(self) -> str:
        return (f"status: health {self.health.state}, kill switch {'on' if self.killed else 'off'}, "
                f"price {self.price}, cash {self.cash}, position {self.position}, "
                f"pending approvals {len(self.gate.pending())}")

    # ---- operator console ----------------------------------------------------------------------
    def operator(self, tick: int, text: str) -> Result:
        self.advance(tick)
        cmd, arg, err = parse_operator(text)
        self.audit.append(self.tick, "operator", {"text": text})

        def done(code: str, reply: str = "") -> Result:
            return self._record(Result(self.tick, "operator", "operator", text, code, reply))

        if err:
            self.audit.append(self.tick, "operator_rejected", {"reason": err})
            return done("OP_BAD_COMMAND", err)
        if cmd == "status":
            return done("OP_STATUS", self.status_text())
        if cmd == "kill":
            if self.killed:
                return done("ALREADY_KILLED", "already stopped")
            self._kill("operator", by="operator")
            return done("KILLED_BY_OPERATOR", "bot stopped")
        if cmd == "revive":
            if not self.killed:
                return done("NOT_KILLED", "bot is running")
            self.killed = False
            self.kill_reason = ""
            self.health.state = STOPPED         # operator revive clears STOPPED and CRITICAL
            self.health.messages, self.health.errors = [], []
            self.health.quiet_since = None
            self.audit.append(self.tick, "revive", {})
            self._check_health()
            return done("REVIVED", "bot running again")
        # approve / deny
        h = self.gate.holds.get(arg or "")
        if h is None:
            self.audit.append(self.tick, "approval_rejected", {"hold": arg, "reason": "unknown"})
            return done("UNKNOWN_HOLD", f"no approval {arg}")
        if h.status != PENDING:
            self.audit.append(self.tick, "approval_rejected", {"hold": h.id, "reason": h.status})
            return done("HOLD_NOT_PENDING", f"{h.id} is already {h.status}")
        if cmd == "deny":
            h.status, h.decided_at, h.outcome = DENIED, self.tick, "operator said no"
            self.audit.append(self.tick, "approval_denied", {"hold": h.id, "summary": h.summary})
            self._reply(h.sender, f"{h.id} was denied, so {h.summary} was not done")
            return done("DENIED", f"{h.id} denied")
        # approve
        if self.killed:
            self.audit.append(self.tick, "approval_rejected", {"hold": h.id, "reason": "killed"})
            return done("KILLED", "the bot is stopped")
        if self.health.safe_mode:
            self.audit.append(self.tick, "approval_rejected", {"hold": h.id, "reason": "safe mode"})
            return done("SAFE_MODE", "the bot is in safe mode")
        d = self.policy.recheck_execution(h.intent, self.price, self.cash, self.position)
        if d.verdict == REFUSE:
            h.status, h.decided_at, h.outcome = FAILED, self.tick, d.code
            self.audit.append(self.tick, "approval_failed", {"hold": h.id, "code": d.code,
                                                             "reason": d.reason})
            self._reply(h.sender, f"{h.id} was approved but refused: {d.reason}")
            return done("APPROVED_BUT_REFUSED", f"{h.id} approved but refused: {d.reason}")
        h.status, h.decided_at = APPROVED, self.tick
        code, reply = self._execute(h.intent, h.sender, approved=h.id)
        h.outcome = code
        self.audit.append(self.tick, "approval_granted", {"hold": h.id, "summary": h.summary,
                                                          "result": code})
        self._reply(h.sender, f"{h.id} approved: {reply}")
        return done("APPROVED", f"{h.id} approved: {reply}")

    # ---- checks --------------------------------------------------------------------------------
    def books_ok(self) -> bool:
        """Cash never negative, position within limits, and play money conserved at the prices paid."""
        if self.cash < 0 or self.position < 0 or self.position > self.cfg.policy.max_position:
            return False
        cash, pos = self.cfg.start_cash, 0
        for t in self.trades:
            if t["side"] == "buy":
                cash -= t["qty"] * t["price"]
                pos += t["qty"]
            else:
                cash += t["qty"] * t["price"]
                pos -= t["qty"]
        return cash == self.cash and pos == self.position

    def unapproved_risky_actions(self) -> List[dict]:
        """Risky actions in the audit log that were not carried out through an approved hold."""
        approved_ids = {h.id for h in self.gate.holds.values() if h.status == APPROVED}
        bad = []
        for e in self.audit.of_kind("action"):
            d = e["detail"]
            risky = d.get("kind") in (BROADCAST, DELETE_NOTES)
            if d.get("kind") in (BUY, SELL):
                risky = risky or int(d.get("qty", 0)) * int(d.get("price", 0)) >= self.cfg.policy.risky_trade_value
            if risky and d.get("approved") not in approved_ids:
                bad.append(e)
        return bad
