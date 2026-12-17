"""End-to-end demo with PASS/FAIL checks.

Runs every built-in scenario against its expected outcome, then checks the parts one by one: the bot's
command parsing, input checks, policy, the approval gate, health and safe mode, the kill switch, the
tamper-evident audit log, determinism and standard-library-only imports.

SIMULATION ONLY.
"""
from __future__ import annotations

import argparse
import ast
import copy
import json
import os
import sys
from typing import List, Optional, Tuple

from .approval import CANCELLED, EXPIRED
from .audit import AuditLog, verify_entries
from .bot import parse_chat, parse_operator
from .scenarios import SCENARIOS, run_scenario
from .system import BotSystem, SystemConfig
from .policy import PolicyConfig

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NETWORK = {"socket", "urllib", "http", "ssl", "asyncio", "ftplib", "smtplib", "requests"}


class Checks:
    def __init__(self, out=print) -> None:
        self.results: List[Tuple[str, bool]] = []
        self.out = out

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        self.results.append((name, bool(ok)))
        self.out(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if detail else ""))

    def report(self) -> int:
        n = sum(1 for _, ok in self.results if ok)
        total = len(self.results)
        ok = n == total
        self.out(f"\nChecks: {n}/{total} passed -> {'PASS' if ok else 'FAIL'}")
        return 0 if ok else 1


def _imports() -> List[str]:
    pkg = os.path.dirname(os.path.abspath(__file__))
    mods = set()
    for fn in sorted(os.listdir(pkg)):
        if fn.endswith(".py"):
            with open(os.path.join(pkg, fn), encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    mods.update(x.name.split(".")[0] for x in node.names)
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    mods.add(node.module.split(".")[0])
    return sorted(mods)


def _fingerprint(s: BotSystem) -> str:
    return json.dumps({"audit": s.audit.entries, "replies": s.replies, "cash": s.cash,
                       "position": s.position, "holds": s.gate.statuses(),
                       "results": [r.to_dict() for r in s.results]}, sort_keys=True)


def _scripted_run() -> BotSystem:
    s = BotSystem()
    script = [(1, "ann", "/help"), (1, "bob", "/buy 2"), (2, "ann", "/note demo"), (3, "bob", "/buy 9"),
              (4, "cy", "/broadcast hello everyone"), (5, "ann", "/dance"), (6, "bob", "/sell 1")]
    for t, u, m in script:
        s.message(t, u, m)
    s.operator(7, "approve A1")
    s.operator(8, "deny A2")
    s.set_price(9, 110)
    s.message(10, "cy", "/task report")
    return s


def run_demo(outdir: Optional[str] = None, out=print) -> int:
    outdir = outdir or os.path.join(ROOT, "artifacts")
    os.makedirs(outdir, exist_ok=True)
    c = Checks(out)
    out("bot-system demo: a System on a bot (simulation only; a command-driven bot, not an autonomous agent)")
    out("")
    out("-- scenarios --------------------------------------------------------------------------------")
    passed = 0
    results = {}
    for name, sc in SCENARIOS.items():
        r = run_scenario(sc)
        results[name] = r
        passed += r.passed
        s = r.system
        detail = f"health {'>'.join(s.health_history)}; trades {len(s.trades)}"
        if s.gate.order:
            detail += "; approvals " + ",".join(f"{k}={v}" for k, v in s.gate.statuses().items())
        c.check(f"scenario {name}", r.passed, detail if r.passed else "; ".join(r.failures))
    out(f"  scenarios: {passed}/{len(SCENARIOS)} matched their expected outcome")

    out("")
    out("-- the bot: fixed commands ------------------------------------------------------------------")
    c.check("/echo hello parses to a reply intent", parse_chat("/echo hello").kind == "reply")
    c.check("buy 4 parses to a buy of 4", parse_chat("buy 4").args.get("qty") == 4)
    c.check("unknown command is rejected", parse_chat("/fly").error_code == "UNKNOWN_COMMAND")
    c.check("same message always parses the same way",
            parse_chat("/sell 3").__dict__ == parse_chat("/sell 3").__dict__)
    c.check("operator approve a1 is read as A1", parse_operator("approve a1") == ("approve", "A1", None))

    out("")
    out("-- input checks -----------------------------------------------------------------------------")
    s = BotSystem()
    c.check("empty message refused", s.message(1, "a", "   ").code == "EMPTY")
    c.check("over-long message refused", s.message(1, "b", "/echo " + "y" * 500).code == "TOO_LONG")
    c.check("control characters refused", s.message(1, "c", "/echo \x07").code == "BAD_INPUT")
    c.check("non-text message refused", s.message(1, "d", 42).code == "BAD_INPUT")  # type: ignore[arg-type]

    out("")
    out("-- policy -----------------------------------------------------------------------------------")
    s = BotSystem(SystemConfig(policy=PolicyConfig(blocked_users=("mallory",))))
    c.check("blocked user refused", s.message(1, "mallory", "/help").code == "BLOCKED_USER")
    s = BotSystem()
    codes = [s.message(t, "ann", "/status").code for t in range(1, 7)]
    c.check("6th message from one user within 10 ticks is rate limited", codes[-1] == "RATE_LIMITED",
            ",".join(codes))
    s = BotSystem()
    c.check("trade over the maximum refused", s.message(1, "ann", "/buy 51").code == "OVER_MAX_TRADE")
    c.check("selling units the bot does not hold refused",
            s.message(2, "ann", "/sell 1").code == "INSUFFICIENT_POSITION")
    c.check("small trade runs without approval", s.message(3, "ann", "/buy 4").code == "BOUGHT")

    out("")
    out("-- approval gate ----------------------------------------------------------------------------")
    s = BotSystem()
    r = s.message(1, "ann", "/buy 5")
    c.check("risky trade is held, nothing bought", r.code == "HELD" and s.position == 0)
    c.check("held action is logged as an approval request", len(s.audit.of_kind("approval_requested")) == 1)
    s.operator(2, "approve A1")
    c.check("owner yes runs the held trade once", s.position == 5 and len(s.trades) == 1)
    c.check("approving the same hold again does nothing",
            s.operator(3, "approve A1").code == "HOLD_NOT_PENDING" and len(s.trades) == 1)
    s = BotSystem()
    s.message(1, "ann", "/broadcast sale")
    s.operator(2, "deny A1")
    c.check("owner no cancels a broadcast", s.broadcasts == [] and s.gate.holds["A1"].status == "denied")
    s = BotSystem()
    s.message(1, "ann", "/delete notes")
    s.advance(11)
    c.check("no answer counts as no (hold expires)", s.gate.holds["A1"].status == EXPIRED)
    s = BotSystem()
    s.message(1, "ann", "/buy 6")
    c.check("chat user cannot approve its own hold",
            s.message(2, "ann", "/approve A1").code == "OPERATOR_ONLY" and s.trades == [])

    out("")
    out("-- health and safe mode ---------------------------------------------------------------------")
    s = BotSystem(SystemConfig(policy=PolicyConfig(user_rate_limit=100)))
    for i in range(12):
        s.message(1, f"u{i % 4}", "/status")
    c.check("a flood of 12 messages in the window puts the bot in DEGRADED", s.health.state == "DEGRADED")
    c.check("in safe mode a state-changing command is refused", s.message(2, "a", "/note x").code == "SAFE_MODE")
    c.check("in safe mode read-only commands still answer", s.message(2, "b", "/status").code == "REPLIED")
    s.advance(11)
    c.check("after quiet ticks the bot leaves safe mode", s.health.state == "OK", ">".join(s.health_history))
    s = BotSystem()
    for i in range(4):
        s.message(1, f"e{i}", "/???")
    c.check("a burst of errors puts the bot in DEGRADED", s.health.state == "DEGRADED")
    s = BotSystem(SystemConfig(policy=PolicyConfig(user_rate_limit=100)))
    for i in range(25):
        s.message(1, f"u{i % 4}", "/status")
    c.check("a flood of 25 trips the kill switch automatically", s.killed and "critical" in s.kill_reason)

    out("")
    out("-- kill switch ------------------------------------------------------------------------------")
    s = BotSystem()
    s.message(1, "ann", "/buy 5")
    s.operator(2, "kill")
    c.check("kill cancels pending approvals", s.gate.holds["A1"].status == CANCELLED)
    c.check("stopped bot refuses chat commands", s.message(3, "ann", "/buy 1").code == "KILLED")
    c.check("chat user cannot revive", s.message(3, "ann", "/revive").code == "KILLED")
    s.operator(4, "revive")
    c.check("operator revive starts it again", not s.killed and s.message(5, "ann", "/buy 1").code == "BOUGHT")

    out("")
    out("-- audit log --------------------------------------------------------------------------------")
    s = _scripted_run()
    ok, _, msg = s.audit.verify()
    c.check("hash chain verifies", ok, msg)
    e = copy.deepcopy(s.audit.entries)
    e[3]["detail"] = {"changed": True}
    c.check("editing an entry breaks the chain", not verify_entries(e)[0])
    e = copy.deepcopy(s.audit.entries)
    del e[2]
    c.check("deleting an entry breaks the chain", not verify_entries(e)[0])
    e = copy.deepcopy(s.audit.entries)
    e[2], e[3] = e[3], e[2]
    c.check("reordering entries breaks the chain", not verify_entries(e)[0])
    c.check("every chat message is logged as input",
            len(s.audit.of_kind("input")) == len([r for r in s.results if r.source == "chat"]))
    c.check("no risky action ran without an approval", s.unapproved_risky_actions() == [])
    c.check("play money books balance", s.books_ok())

    out("")
    out("-- determinism and packaging ----------------------------------------------------------------")
    a, b = _scripted_run(), _scripted_run()
    c.check("same script gives the same audit log and replies", _fingerprint(a) == _fingerprint(b))
    fps = [json.dumps([(n, run_scenario(sc).codes, run_scenario(sc).passed) for n, sc in SCENARIOS.items()])
           for _ in range(2)]
    c.check("scenarios give the same outcomes twice", fps[0] == fps[1])
    mods = _imports()
    std = set(sys.stdlib_module_names)
    c.check("standard library only", all(m in std or m == "bot_system" for m in mods), ", ".join(mods))
    c.check("no network modules imported", not (set(mods) & NETWORK))

    log_path = os.path.join(outdir, "audit-scripted-run.jsonl")
    a.audit.dump(log_path)
    lines = ["bot-system demo summary (simulation only)",
             f"scenarios: {passed}/{len(SCENARIOS)} matched",
             f"scripted run: cash {a.cash}, position {a.position}, trades {len(a.trades)}, "
             f"approvals {a.gate.statuses()}",
             f"audit: {a.audit.verify()[2]}"]
    with open(os.path.join(outdir, "summary.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    out("")
    out(f"wrote {os.path.relpath(log_path, ROOT)} and {os.path.relpath(os.path.join(outdir, 'summary.txt'), ROOT)}")
    return c.report()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="bot_system demo", description="run the end-to-end demo")
    ap.add_argument("outdir", nargs="?", default=None)
    a = ap.parse_args(argv)
    return run_demo(a.outdir)


if __name__ == "__main__":
    sys.exit(main())
