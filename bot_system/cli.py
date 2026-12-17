"""Command line: list-scenarios, run, demo, verify-log, chat.

SIMULATION ONLY.
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import List, Optional

from . import __version__
from .audit import AuditLog
from .scenarios import SCENARIOS, Scenario, get, run_scenario
from .system import BotSystem


def expect_text(sc: Scenario) -> str:
    ex = sc.expect
    parts = []
    if ex.codes is not None:
        parts.append("codes " + ",".join(ex.codes))
    for hid, st in ex.holds.items():
        parts.append(f"{hid} {st}")
    if ex.killed is not None:
        parts.append("stopped" if ex.killed else "running")
    if ex.health is not None:
        parts.append("health " + ex.health)
    if ex.log_copy_ok is False:
        parts.append("edited log copy broken")
    return "; ".join(parts) or "invariants only"


def print_result(sc: Scenario, r, timeline: bool = True) -> None:
    s = r.system
    print(f"scenario: {sc.name}")
    print(f"  {sc.description}")
    if timeline:
        print("audit log:")
        for e in s.audit.entries:
            if e["kind"] == "start":
                continue
            d = ", ".join(f"{k}={v}" for k, v in e["detail"].items())
            print(f"  tick {e['tick']:4d}  {e['kind']:<20} {d}")
    print("result:")
    print(f"  codes      {','.join(r.codes)}")
    print(f"  cash       {s.cash}   position {s.position}   trades {len(s.trades)}")
    print(f"  notes      {' | '.join(s.notes) if s.notes else 'none'}")
    print(f"  approvals  {', '.join(f'{k}={v}' for k, v in s.gate.statuses().items()) or 'none'}")
    print(f"  health     {'>'.join(s.health_history)}   kill switch {'on' if s.killed else 'off'}")
    print(f"  audit log  {s.audit.verify()[2]}")
    print("expected: " + expect_text(sc) + ("  -> MATCH" if r.passed else "  -> MISMATCH: " + "; ".join(r.failures)))


def result_dict(sc: Scenario, r) -> dict:
    s = r.system
    return {"scenario": sc.name, "passed": r.passed, "failures": r.failures, "codes": r.codes,
            "cash": s.cash, "position": s.position, "notes": s.notes, "holds": s.gate.statuses(),
            "killed": s.killed, "health": s.health.state, "health_seen": s.health_history,
            "audit_verified": s.audit.verify()[0]}


def cmd_list(a) -> int:
    if a.json:
        print(json.dumps([{"name": s.name, "description": s.description, "expected": expect_text(s)}
                          for s in SCENARIOS.values()], indent=2))
    else:
        for s in SCENARIOS.values():
            print(f"{s.name:<30} {s.description}")
    return 0


def cmd_run(a) -> int:
    try:
        sc = get(a.scenario)
    except KeyError as e:
        print(e.args[0], file=sys.stderr)
        return 2
    r = run_scenario(sc)
    if a.log:
        r.system.audit.dump(a.log)
    if a.json:
        print(json.dumps(result_dict(sc, r), indent=2))
    else:
        print_result(sc, r, timeline=not a.brief)
    return 0 if r.passed else 1


def cmd_demo(a) -> int:
    from .demo import run_demo
    return run_demo(a.outdir)


def cmd_verify(a) -> int:
    try:
        log = AuditLog.load(a.path)
    except (OSError, ValueError) as e:
        print(f"cannot read {a.path}: {e}", file=sys.stderr)
        return 2
    ok, seq, msg = log.verify()
    print(("OK: " if ok else "TAMPERED: ") + msg)
    return 0 if ok else 1


def cmd_chat(a) -> int:
    """Talk to the simulated bot from the terminal.  Lines starting with ! are operator commands."""
    s = BotSystem()
    tick = 0
    print("simulated bot. type a command like /help. '!kill', '!approve A1' are operator commands. Ctrl-D quits.")
    for line in sys.stdin:
        line = line.rstrip("\n")
        if not line.strip():
            continue
        tick += 1
        before = len(s.replies)
        if line.startswith("!"):
            r = s.operator(tick, line[1:])
            print(f"  [{r.code}] {r.reply}")
        else:
            user, _, text = line.partition(":") if ":" in line else (a.user, ":", line)
            r = s.message(tick, user.strip(), text.strip())
            print(f"  [{r.code}]")
        for rep in s.replies[before:]:
            print(f"  -> {rep['to']}: {rep['text']}")
    ok, _, msg = s.audit.verify()
    print(f"audit log: {msg}")
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="bot_system",
                                description="A System on a bot (simulation only).")
    p.add_argument("--version", action="version", version=f"bot-system {__version__}")
    sub = p.add_subparsers(dest="cmd")
    q = sub.add_parser("list-scenarios", help="list the built-in scenarios")
    q.add_argument("--json", action="store_true")
    q.set_defaults(func=cmd_list)
    q = sub.add_parser("run", help="run one scenario")
    q.add_argument("scenario")
    q.add_argument("--json", action="store_true")
    q.add_argument("--brief", action="store_true", help="hide the audit log")
    q.add_argument("--log", help="write the audit log to this file")
    q.set_defaults(func=cmd_run)
    q = sub.add_parser("demo", help="run every scenario and the component checks")
    q.add_argument("outdir", nargs="?", default=None)
    q.set_defaults(func=cmd_demo)
    q = sub.add_parser("verify-log", help="check a saved audit log for tampering")
    q.add_argument("path")
    q.set_defaults(func=cmd_verify)
    q = sub.add_parser("chat", help="talk to the simulated bot (lines starting with ! are operator commands)")
    q.add_argument("--user", default="you")
    q.set_defaults(func=cmd_chat)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    p = build_parser()
    a = p.parse_args(argv)
    if not getattr(a, "func", None):
        p.print_help()
        return 2
    return a.func(a)
