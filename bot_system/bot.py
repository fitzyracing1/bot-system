"""The bot itself: a classic command-driven chat / trading / task bot.

SIMULATION ONLY.  No network, no chat platform, no real money.

A *bot* here follows fixed commands and rules.  It does not set its own goals, plan, or choose tools the
way an autonomous agent does: every message is parsed into exactly one command, and every command maps
to exactly one intended action (or a canned reply).  The system around the bot decides whether that
action is allowed to happen.

Commands (chat users):
  /help                 list commands
  /echo <text>          repeat text
  /status               bot state, health, price, cash, position
  /price                current simulated price
  /note <text>          store a note
  /notes                list notes
  /buy <qty>            buy qty units at the current price (simulated play money)
  /sell <qty>           sell qty units
  /broadcast <text>     send text to every user            (always risky)
  /delete notes         delete every note                 (always risky)
  /task ping|report     run a fixed task

Operator commands (only the owner console, never chat users):
  kill | revive | approve <id> | deny <id> | status
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

MAX_TEXT = 200          # longest accepted message
MAX_QTY = 1_000_000     # largest accepted quantity

CHAT_COMMANDS = ("help", "echo", "status", "price", "note", "notes", "buy", "sell", "broadcast",
                 "delete", "task")
OPERATOR_COMMANDS = ("kill", "revive", "approve", "deny", "status")
TASKS = ("ping", "report")
RISKY_ALWAYS = ("broadcast", "delete")

# intents
REPLY = "reply"
NOTE = "note"
BUY = "buy"
SELL = "sell"
BROADCAST = "broadcast"
DELETE_NOTES = "delete_notes"
TASK = "task"


@dataclass
class Message:
    tick: int
    sender: str
    text: str
    channel: str = "chat"      # chat | operator


@dataclass
class Intent:
    """What the bot wants to do after parsing one message."""
    command: str
    kind: str                          # one of the intent constants, or "invalid"
    args: Dict[str, object] = field(default_factory=dict)
    error: Optional[str] = None        # parse problem, if any
    error_code: str = ""

    @property
    def valid(self) -> bool:
        return self.error is None


_QTY = re.compile(r"^[0-9]{1,7}$")


def _bad(command: str, code: str, msg: str) -> Intent:
    return Intent(command=command, kind="invalid", error=msg, error_code=code)


def parse_chat(text: str) -> Intent:
    """Parse one chat message into an intent.  Pure and deterministic."""
    if not isinstance(text, str):
        return _bad("", "BAD_INPUT", "message is not text")
    if len(text) > MAX_TEXT:
        return _bad("", "TOO_LONG", f"message longer than {MAX_TEXT} characters")
    if any(ord(ch) < 32 and ch not in "\t" for ch in text):
        return _bad("", "BAD_INPUT", "message contains control characters")
    s = text.strip()
    if not s:
        return _bad("", "EMPTY", "empty message")
    if s.startswith("/"):
        s = s[1:]
    parts = s.split(None, 1)
    if not parts:
        return _bad("", "UNKNOWN_COMMAND", "no command after /")
    cmd = parts[0].lower()
    rest = parts[1].strip() if len(parts) > 1 else ""
    if cmd in OPERATOR_COMMANDS and cmd != "status":
        return _bad(cmd, "OPERATOR_ONLY", f"/{cmd} can only come from the operator console")
    if cmd not in CHAT_COMMANDS:
        return _bad(cmd, "UNKNOWN_COMMAND", f"unknown command /{cmd}")
    if cmd in ("help", "status", "price", "notes"):
        if rest:
            return _bad(cmd, "BAD_ARGS", f"/{cmd} takes no arguments")
        return Intent(cmd, REPLY)
    if cmd in ("echo", "note", "broadcast"):
        if not rest:
            return _bad(cmd, "BAD_ARGS", f"/{cmd} needs some text")
        return Intent(cmd, {"echo": REPLY, "note": NOTE, "broadcast": BROADCAST}[cmd], {"text": rest})
    if cmd in ("buy", "sell"):
        if not _QTY.match(rest) or int(rest) == 0 or int(rest) > MAX_QTY:
            return _bad(cmd, "BAD_ARGS", f"/{cmd} needs a whole quantity from 1 to {MAX_QTY}")
        return Intent(cmd, BUY if cmd == "buy" else SELL, {"qty": int(rest)})
    if cmd == "delete":
        if rest.lower() != "notes":
            return _bad(cmd, "BAD_ARGS", "/delete needs 'notes'")
        return Intent(cmd, DELETE_NOTES)
    if cmd == "task":
        if rest.lower() not in TASKS:
            return _bad(cmd, "BAD_ARGS", "/task needs one of: " + ", ".join(TASKS))
        return Intent(cmd, TASK, {"task": rest.lower()})
    return _bad(cmd, "UNKNOWN_COMMAND", f"unknown command /{cmd}")


def parse_operator(text: str) -> Tuple[str, Optional[str], Optional[str]]:
    """Parse an operator console command.  Returns (command, argument, error)."""
    s = (text or "").strip()
    if s.startswith("/"):
        s = s[1:]
    parts = s.split()
    if not parts:
        return "", None, "empty operator command"
    cmd = parts[0].lower()
    if cmd not in OPERATOR_COMMANDS:
        return cmd, None, f"unknown operator command {cmd}"
    if cmd in ("approve", "deny"):
        if len(parts) != 2:
            return cmd, None, f"{cmd} needs an approval id"
        return cmd, parts[1].upper(), None
    if len(parts) != 1:
        return cmd, None, f"{cmd} takes no arguments"
    return cmd, None, None


HELP_TEXT = ("commands: /help /echo <text> /status /price /note <text> /notes /buy <qty> /sell <qty> "
             "/broadcast <text> /delete notes /task ping|report")
