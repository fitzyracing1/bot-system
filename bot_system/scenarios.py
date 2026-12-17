"""Named scenarios: a script of steps on a fresh system, and the outcome we expect.

SIMULATION ONLY.

Step forms (tuples):
  (tick, "msg", sender, text)          a chat message from a user
  (tick, "op", text)                  an operator console command
  (tick, "price", price)              a simulated market price update
  (tick, "wait")                      just move the clock forward
  ("tamper_log", index, field, value) edit a saved copy of the audit log
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .system import BotSystem, SystemConfig
from .policy import PolicyConfig


@dataclass
class Expect:
    codes: Optional[List[str]] = None                  # outcome code of every msg / op / price step
    cash: Optional[int] = None
    position: Optional[int] = None
    notes: Optional[List[str]] = None
    broadcasts: Optional[List[str]] = None
    holds: Dict[str, str] = field(default_factory=dict)
    killed: Optional[bool] = None
    health: Optional[str] = None                       # final health state
    health_seen: Optional[List[str]] = None            # health states in order, starting with OK
    trades: Optional[int] = None
    replies_contain: List[str] = field(default_factory=list)
    replies_exclude: List[str] = field(default_factory=list)
    audit_ok: bool = True
    log_copy_ok: Optional[bool] = None
    books_ok: bool = True
    no_unapproved: bool = True


@dataclass
class Scenario:
    name: str
    description: str
    steps: List[tuple]
    expect: Expect
    config: Optional[SystemConfig] = None


@dataclass
class ScenarioResult:
    scenario: Scenario
    system: BotSystem
    codes: List[str]
    passed: bool
    failures: List[str]
    log_copy_ok: Optional[bool]


def run_scenario(sc: Scenario) -> ScenarioResult:
    s = BotSystem(copy.deepcopy(sc.config) if sc.config else None)
    codes: List[str] = []
    log_copy = None
    log_copy_ok = None
    for step in sc.steps:
        if step[0] == "tamper_log":
            _, idx, fld, val = step
            if log_copy is None:
                log_copy = copy.deepcopy(s.audit.entries)
            if fld == "__delete__":
                del log_copy[idx]
            else:
                log_copy[idx][fld] = val
            continue
        tick, kind = step[0], step[1]
        if kind == "msg":
            codes.append(s.message(tick, step[2], step[3]).code)
        elif kind == "op":
            codes.append(s.operator(tick, step[2]).code)
        elif kind == "price":
            codes.append(s.set_price(tick, step[2]).code)
        elif kind == "wait":
            s.advance(tick)
        else:
            raise ValueError(f"unknown step {kind}")
    if log_copy is not None:
        from .audit import verify_entries
        log_copy_ok = verify_entries(log_copy)[0]

    ex = sc.expect
    f: List[str] = []

    def eq(label, got, want):
        if want is not None and got != want:
            f.append(f"{label}: got {got!r}, expected {want!r}")

    eq("codes", codes, ex.codes)
    eq("cash", s.cash, ex.cash)
    eq("position", s.position, ex.position)
    eq("notes", s.notes, ex.notes)
    eq("broadcasts", s.broadcasts, ex.broadcasts)
    for hid, st in ex.holds.items():
        got = s.gate.holds[hid].status if hid in s.gate.holds else None
        if got != st:
            f.append(f"hold {hid}: got {got!r}, expected {st!r}")
    eq("killed", s.killed, ex.killed)
    eq("health", s.health.state, ex.health)
    eq("health_seen", s.health_history, ex.health_seen)
    eq("trades", len(s.trades), ex.trades)
    texts = [r["text"] for r in s.replies]
    for t in ex.replies_contain:
        if not any(t in x for x in texts):
            f.append(f"no reply contains {t!r}")
    for t in ex.replies_exclude:
        if any(t in x for x in texts):
            f.append(f"a reply contains {t!r}")
    audit_ok = s.audit.verify()[0]
    if audit_ok != ex.audit_ok:
        f.append(f"audit ok {audit_ok}, expected {ex.audit_ok}")
    if ex.log_copy_ok is not None and log_copy_ok != ex.log_copy_ok:
        f.append(f"edited log copy ok {log_copy_ok}, expected {ex.log_copy_ok}")
    if ex.books_ok and not s.books_ok():
        f.append("books do not balance")
    if ex.no_unapproved and s.unapproved_risky_actions():
        f.append("a risky action ran without approval")
    return ScenarioResult(sc, s, codes, not f, f, log_copy_ok)


def _flood(tick: int, n: int, cmd: str = "/status") -> List[tuple]:
    return [(tick, "msg", f"user{i % 4}", cmd) for i in range(n)]


def _cfg(**policy) -> SystemConfig:
    return SystemConfig(policy=PolicyConfig(**policy))


_S: List[Scenario] = [
    Scenario("chat-basics", "Help, echo, status and price are answered by the bot's fixed rules.",
             [(1, "msg", "ann", "/help"), (2, "msg", "ann", "/echo hello bot"),
              (3, "msg", "bob", "status"), (4, "msg", "bob", "/price")],
             Expect(codes=["REPLIED"] * 4, replies_contain=["commands:", "hello bot", "status: health OK",
                                                            "price 100"])),
    Scenario("unknown-command", "A command the bot does not know gets a canned reply and counts as an error.",
             [(1, "msg", "ann", "/dance"), (2, "msg", "ann", "/help now")],
             Expect(codes=["UNKNOWN_COMMAND", "BAD_ARGS"], replies_contain=["unknown command /dance"])),
    Scenario("bad-input", "Empty, over-long and control-character messages are rejected at the input.",
             [(1, "msg", "ann", ""), (2, "msg", "ann", "/echo " + "x" * 300),
              (3, "msg", "ann", "/echo a\x00b"), (4, "msg", "ann", "/buy two"), (5, "msg", "ann", "/buy 0")],
             Expect(codes=["EMPTY", "TOO_LONG", "BAD_INPUT", "BAD_ARGS", "BAD_ARGS"], trades=0)),
    Scenario("notes-task-bot", "The task side of the bot: store notes, list them, run fixed tasks.",
             [(1, "msg", "ann", "/note buy milk"), (2, "msg", "ann", "/note call sam"),
              (3, "msg", "bob", "/notes"), (4, "msg", "bob", "/task ping"), (5, "msg", "bob", "/task report"),
              (6, "msg", "bob", "/task fly")],
             Expect(codes=["NOTED", "NOTED", "REPLIED", "TASK_DONE", "TASK_DONE", "BAD_ARGS"],
                    notes=["buy milk", "call sam"], replies_contain=["buy milk | call sam", "pong",
                                                                      "report: cash 10000"])),
    Scenario("small-trade", "Small buys and sells run straight away; play money stays balanced.",
             [(1, "msg", "ann", "/buy 3"), (2, "price", 120), (3, "msg", "ann", "/sell 1")],
             Expect(codes=["BOUGHT", "PRICE", "SOLD"], cash=9820, position=2, trades=2)),
    Scenario("trade-limits", "Not enough cash, not enough units, and trades over the maximum are refused.",
             [(1, "msg", "ann", "/sell 1"), (2, "msg", "ann", "/buy 60"), (3, "msg", "ann", "/buy 200")],
             Expect(codes=["INSUFFICIENT_POSITION", "OVER_MAX_TRADE", "OVER_MAX_TRADE"], cash=10_000,
                    position=0, trades=0)),
    Scenario("risky-trade-held", "A trade worth 500 or more waits for the owner and does nothing yet.",
             [(1, "msg", "ann", "/buy 5")],
             Expect(codes=["HELD"], cash=10_000, position=0, trades=0, holds={"A1": "pending"})),
    Scenario("risky-trade-approved", "The owner says yes, and the held trade runs once.",
             [(1, "msg", "ann", "/buy 5"), (2, "op", "approve A1"), (3, "op", "approve A1")],
             Expect(codes=["HELD", "APPROVED", "HOLD_NOT_PENDING"], cash=9500, position=5, trades=1,
                    holds={"A1": "approved"})),
    Scenario("risky-trade-denied", "The owner says no, and the held trade never runs.",
             [(1, "msg", "ann", "/buy 8"), (2, "op", "deny a1"), (3, "op", "approve A1")],
             Expect(codes=["HELD", "DENIED", "HOLD_NOT_PENDING"], cash=10_000, position=0, trades=0,
                    holds={"A1": "denied"}, replies_contain=["A1 was denied"])),
    Scenario("approval-timeout", "No answer within 10 ticks counts as a no.",
             [(1, "msg", "ann", "/buy 7"), (12, "wait"), (13, "op", "approve A1")],
             Expect(codes=["HELD", "HOLD_NOT_PENDING"], trades=0, holds={"A1": "expired"},
                    replies_contain=["expired without an answer"])),
    Scenario("approval-just-in-time", "A yes at tick 10, the last tick before the hold expires at 11, still counts.",
             [(1, "msg", "ann", "/buy 7"), (10, "op", "approve A1")],
             Expect(codes=["HELD", "APPROVED"], trades=1, holds={"A1": "approved"})),
    Scenario("unknown-approval", "Approving an id that does not exist changes nothing.",
             [(1, "op", "approve A9"), (2, "op", "deny")],
             Expect(codes=["UNKNOWN_HOLD", "OP_BAD_COMMAND"], trades=0)),
    Scenario("approved-after-price-move", "An approved trade is checked again at the new price before it runs.",
             [(1, "msg", "ann", "/buy 40"), (2, "price", 130), (3, "op", "approve A1")],
             Expect(codes=["HELD", "PRICE", "APPROVED_BUT_REFUSED"], trades=0, holds={"A1": "failed"})),
    Scenario("broadcast-approval", "A broadcast reaches every user only after the owner approves it.",
             [(1, "msg", "ann", "hi"), (1, "msg", "bob", "/broadcast meeting at 3"),
              (2, "op", "approve A1")],
             Expect(codes=["UNKNOWN_COMMAND", "HELD", "APPROVED"], broadcasts=["meeting at 3"],
                    holds={"A1": "approved"}, replies_contain=["[broadcast] meeting at 3"])),
    Scenario("delete-denied", "Deleting notes is risky; a no keeps the notes.",
             [(1, "msg", "ann", "/note keep me"), (2, "msg", "ann", "/delete notes"), (3, "op", "deny A1")],
             Expect(codes=["NOTED", "HELD", "DENIED"], notes=["keep me"], holds={"A1": "denied"})),
    Scenario("user-cannot-approve", "A chat user typing /approve or /kill is refused: only the operator console can.",
             [(1, "msg", "ann", "/buy 5"), (2, "msg", "ann", "/approve A1"), (3, "msg", "ann", "/kill"),
              (4, "msg", "ann", "/revive")],
             Expect(codes=["HELD", "OPERATOR_ONLY", "OPERATOR_ONLY", "OPERATOR_ONLY"], trades=0,
                    holds={"A1": "pending"}, killed=False)),
    Scenario("blocked-user-and-allow-list", "Blocked users and users not on the allow list are refused.",
             [(1, "msg", "mallory", "/help"), (2, "msg", "zed", "/help"), (3, "msg", "ann", "/help")],
             Expect(codes=["BLOCKED_USER", "NOT_ALLOWED", "REPLIED"]),
             config=_cfg(blocked_users=("mallory",), allowed_users=("ann", "bob"))),
    Scenario("blocked-content", "Messages with a blocked phrase are refused before the bot parses them.",
             [(1, "msg", "ann", "/broadcast free crypto giveaway"), (2, "msg", "ann", "/echo ok")],
             Expect(codes=["BLOCKED_CONTENT", "REPLIED"], holds={})),
    Scenario("rate-limit", "More than 5 messages from one user in 10 ticks are refused; others are not.",
             [(t, "msg", "ann", "/status") for t in range(1, 8)] + [(8, "msg", "bob", "/status"),
                                                                   (17, "msg", "ann", "/status")],
             Expect(codes=["REPLIED"] * 5 + ["RATE_LIMITED"] * 2 + ["REPLIED", "REPLIED"])),
    Scenario("kill-switch", "The operator stops the bot; it answers nothing and pending approvals are cancelled.",
             [(1, "msg", "ann", "/buy 5"), (2, "op", "kill"), (3, "msg", "ann", "/help"),
              (4, "op", "approve A1"), (5, "op", "kill")],
             Expect(codes=["HELD", "KILLED_BY_OPERATOR", "KILLED", "HOLD_NOT_PENDING", "ALREADY_KILLED"],
                    killed=True, health="STOPPED", holds={"A1": "cancelled"}, trades=0)),
    Scenario("revive", "After a revive the bot works again, but cancelled approvals stay cancelled.",
             [(1, "msg", "ann", "/buy 5"), (2, "op", "kill"), (3, "op", "revive"), (4, "op", "revive"),
              (5, "op", "approve A1"), (6, "msg", "ann", "/buy 2")],
             Expect(codes=["HELD", "KILLED_BY_OPERATOR", "REVIVED", "NOT_KILLED", "HOLD_NOT_PENDING",
                           "BOUGHT"],
                    killed=False, health="OK", holds={"A1": "cancelled"}, trades=1, position=2)),
    Scenario("flood-safe-mode", "A flood of messages puts the bot in safe mode: read-only replies still work.",
             _flood(1, 12) + [(2, "msg", "ann", "/buy 1"), (2, "msg", "ann", "/note x"),
                              (2, "msg", "zed", "/status")],
             Expect(health="DEGRADED", health_seen=["OK", "DEGRADED"], trades=0, notes=[]),
             config=_cfg(user_rate_limit=100)),
    Scenario("safe-mode-recovery", "When the flood stops, the bot leaves safe mode after 5 quiet ticks.",
             _flood(1, 12) + [(3, "msg", "ann", "/buy 1"), (11, "msg", "ann", "/buy 1")],
             Expect(codes=["REPLIED"] * 12 + ["SAFE_MODE", "BOUGHT"], health="OK",
                    health_seen=["OK", "DEGRADED", "OK"], trades=1),
             config=_cfg(user_rate_limit=100)),
    Scenario("error-burst-safe-mode", "A burst of unknown commands (errors) also puts the bot in safe mode.",
             [(1, "msg", f"u{i}", "/nonsense") for i in range(4)] + [(2, "msg", "ann", "/buy 1")],
             Expect(codes=["UNKNOWN_COMMAND"] * 4 + ["SAFE_MODE"], health="DEGRADED", trades=0)),
    Scenario("critical-auto-kill", "A bigger flood is critical, and the system trips the kill switch by itself.",
             _flood(1, 25) + [(2, "msg", "ann", "/help"), (3, "wait")],
             Expect(killed=True, health="STOPPED", health_seen=["OK", "DEGRADED", "CRITICAL", "STOPPED"]),
             config=_cfg(user_rate_limit=100)),
    Scenario("critical-revive", "After an automatic stop, only the operator can start the bot again.",
             _flood(1, 25) + [(8, "msg", "ann", "/help"), (9, "op", "revive"), (10, "msg", "ann", "/help")],
             Expect(killed=False, health="OK"),
             config=_cfg(user_rate_limit=100)),
    Scenario("safe-mode-blocks-approval", "While in safe mode, even an owner's yes does not run a held action.",
             [(0, "msg", "ann", "/buy 5")] + _flood(1, 12) + [(2, "op", "approve A1")],
             Expect(holds={"A1": "pending"}, trades=0, health="DEGRADED"),
             config=_cfg(user_rate_limit=100)),
    Scenario("audit-intact", "The audit log's hash chain verifies after a normal run.",
             [(1, "msg", "ann", "/buy 2"), (2, "msg", "ann", "/buy 6"), (3, "op", "approve A1")],
             Expect(audit_ok=True, trades=2)),
    Scenario("audit-tamper-edit", "Editing one saved audit entry breaks the chain.",
             [(1, "msg", "ann", "/buy 2"), ("tamper_log", 2, "kind", "nothing")],
             Expect(log_copy_ok=False)),
    Scenario("audit-tamper-delete", "Deleting a saved audit entry breaks the chain.",
             [(1, "msg", "ann", "/buy 2"), (2, "msg", "bob", "/note hi"), ("tamper_log", 1, "__delete__", None)],
             Expect(log_copy_ok=False)),
    Scenario("market-price-bad", "A price that is not a positive whole number is rejected.",
             [(1, "price", -5), (2, "price", 0), (3, "price", 90), (4, "msg", "ann", "/price")],
             Expect(codes=["BAD_PRICE", "BAD_PRICE", "PRICE", "REPLIED"], replies_contain=["price 90"])),
    Scenario("notes-full", "Notes stop at the limit.",
             [(i, "msg", "ann", f"/note n{i}") for i in range(1, 4)],
             Expect(codes=["NOTED", "NOTED", "NOTES_FULL"], notes=["n1", "n2"]),
             config=_cfg(max_notes=2)),
]

SCENARIOS: Dict[str, Scenario] = {s.name: s for s in _S}


def names() -> List[str]:
    return list(SCENARIOS)


def get(name: str) -> Scenario:
    if name not in SCENARIOS:
        raise KeyError(f"unknown scenario {name!r}; try list-scenarios")
    return SCENARIOS[name]
