import pytest

from tests.helpers import ROOT  # noqa: F401
from bot_system.bot import parse_chat, parse_operator


@pytest.mark.parametrize("text,kind,cmd", [
    ("/help", "reply", "help"),
    ("HELP", "reply", "help"),
    ("  /echo  hi there ", "reply", "echo"),
    ("/status", "reply", "status"),
    ("/price", "reply", "price"),
    ("/notes", "reply", "notes"),
    ("/note milk", "note", "note"),
    ("/buy 3", "buy", "buy"),
    ("/sell 3", "sell", "sell"),
    ("/broadcast hi all", "broadcast", "broadcast"),
    ("/delete notes", "delete_notes", "delete"),
    ("/DELETE Notes", "delete_notes", "delete"),
    ("/task ping", "task", "task"),
    ("/task REPORT", "task", "task"),
])
def test_valid_commands(text, kind, cmd):
    i = parse_chat(text)
    assert i.valid and i.kind == kind and i.command == cmd


def test_echo_keeps_text_case():
    assert parse_chat("/echo Hello There").args["text"] == "Hello There"


@pytest.mark.parametrize("text,code", [
    ("", "EMPTY"),
    ("   ", "EMPTY"),
    ("/", "UNKNOWN_COMMAND"),
    ("/fly", "UNKNOWN_COMMAND"),
    ("/echo", "BAD_ARGS"),
    ("/note", "BAD_ARGS"),
    ("/broadcast", "BAD_ARGS"),
    ("/help me", "BAD_ARGS"),
    ("/buy", "BAD_ARGS"),
    ("/buy -1", "BAD_ARGS"),
    ("/buy 1.5", "BAD_ARGS"),
    ("/buy 0", "BAD_ARGS"),
    ("/buy 2000000", "BAD_ARGS"),
    ("/sell two", "BAD_ARGS"),
    ("/delete everything", "BAD_ARGS"),
    ("/task", "BAD_ARGS"),
    ("/task fly", "BAD_ARGS"),
    ("/kill", "OPERATOR_ONLY"),
    ("/revive", "OPERATOR_ONLY"),
    ("/approve A1", "OPERATOR_ONLY"),
    ("/deny A1", "OPERATOR_ONLY"),
    ("/echo " + "x" * 250, "TOO_LONG"),
    ("/echo a\x00b", "BAD_INPUT"),
    ("/echo a\nb", "BAD_INPUT"),
])
def test_invalid_commands(text, code):
    i = parse_chat(text)
    assert not i.valid and i.error_code == code, (text, i)


def test_non_text():
    assert parse_chat(None).error_code == "BAD_INPUT"  # type: ignore[arg-type]
    assert parse_chat(5).error_code == "BAD_INPUT"  # type: ignore[arg-type]


def test_tab_allowed():
    assert parse_chat("/echo a\tb").valid


def test_operator_parsing():
    assert parse_operator("kill") == ("kill", None, None)
    assert parse_operator("/REVIVE") == ("revive", None, None)
    assert parse_operator("approve a3") == ("approve", "A3", None)
    assert parse_operator("deny A1")[1] == "A1"
    assert parse_operator("status") == ("status", None, None)
    assert parse_operator("")[2]
    assert parse_operator("approve")[2]
    assert parse_operator("kill now")[2]
    assert parse_operator("dance")[2]
