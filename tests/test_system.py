import pytest

from tests.helpers import ROOT  # noqa: F401
from bot_system.policy import PolicyConfig
from bot_system.system import BotSystem, SystemConfig


def codes_of(s, kind):
    return [e["detail"].get("code") for e in s.audit.of_kind(kind)]


def test_start_state():
    s = BotSystem()
    assert s.cash == 10_000 and s.position == 0 and s.price == 100
    assert not s.killed and s.health.state == "OK"
    assert s.audit.entries[0]["kind"] == "start"


def test_replies_and_echo():
    s = BotSystem()
    assert s.message(1, "ann", "/echo hi").reply == "hi"
    assert s.message(1, "ann", "/price").reply == "price 100"
    assert "health OK" in s.message(1, "ann", "/status").reply


def test_small_buy_and_sell():
    s = BotSystem()
    assert s.message(1, "ann", "/buy 3").code == "BOUGHT"
    assert (s.cash, s.position) == (9700, 3)
    s.set_price(2, 110)
    assert s.message(3, "ann", "/sell 2").code == "SOLD"
    assert (s.cash, s.position) == (9920, 1)
    assert s.books_ok() and s.value() == 9920 + 110


def test_notes_and_tasks():
    s = BotSystem()
    s.message(1, "ann", "/note a")
    s.message(1, "ann", "/note b")
    assert s.message(1, "bob", "/notes").reply == "notes: a | b"
    assert s.message(1, "bob", "/task ping").reply == "pong"
    assert "notes 2" in s.message(1, "bob", "/task report").reply


def test_time_cannot_go_backwards():
    s = BotSystem()
    s.message(5, "ann", "/help")
    with pytest.raises(ValueError):
        s.message(4, "ann", "/help")


def test_every_message_logged_as_input():
    s = BotSystem()
    for i in range(3):
        s.message(i, f"u{i}", "/help")
    assert len(s.audit.of_kind("input")) == 3


def test_risky_trade_held_then_approved():
    s = BotSystem()
    r = s.message(1, "ann", "/buy 5")
    assert r.code == "HELD" and r.hold == "A1" and s.position == 0
    assert s.gate.holds["A1"].expires == 11
    r = s.operator(3, "approve A1")
    assert r.code == "APPROVED" and s.position == 5 and s.cash == 9500
    assert s.unapproved_risky_actions() == []


def test_risky_sell_held():
    s = BotSystem()
    s.message(1, "ann", "/buy 4")
    s.message(1, "ann", "/buy 4")
    assert s.message(2, "ann", "/sell 5").code == "HELD"
    assert s.operator(3, "approve A1").code == "APPROVED"
    assert s.position == 3


def test_denied_trade_never_runs():
    s = BotSystem()
    s.message(1, "ann", "/buy 6")
    assert s.operator(2, "deny A1").code == "DENIED"
    assert s.trades == [] and s.gate.holds["A1"].status == "denied"


def test_hold_expires_at_timeout():
    s = BotSystem()
    s.message(1, "ann", "/buy 6")
    s.advance(10)
    assert s.gate.holds["A1"].status == "pending"
    s.advance(11)
    assert s.gate.holds["A1"].status == "expired"
    assert s.operator(12, "approve A1").code == "HOLD_NOT_PENDING"
    assert s.trades == []


def test_custom_timeout():
    s = BotSystem(SystemConfig(approval_timeout=2))
    s.message(1, "ann", "/buy 6")
    s.advance(3)
    assert s.gate.holds["A1"].status == "expired"


def test_hold_ids_increase():
    s = BotSystem()
    s.message(1, "ann", "/buy 6")
    s.message(1, "bob", "/broadcast hi")
    assert s.gate.order == ["A1", "A2"]


def test_broadcast_reaches_every_user_after_approval():
    s = BotSystem()
    s.message(1, "ann", "/help")
    s.message(1, "bob", "/help")
    s.message(1, "cy", "/broadcast news")
    assert s.broadcasts == []
    s.operator(2, "approve A1")
    got = {r["to"] for r in s.replies if r["text"] == "[broadcast] news"}
    assert got == {"ann", "bob", "cy"} and s.broadcasts == ["news"]


def test_delete_notes_needs_approval():
    s = BotSystem()
    s.message(1, "ann", "/note a")
    assert s.message(2, "ann", "/delete notes").code == "HELD" and s.notes == ["a"]
    s.operator(3, "approve A1")
    assert s.notes == []


def test_approved_trade_rechecked_at_new_price():
    s = BotSystem()
    s.message(1, "ann", "/buy 40")
    s.set_price(2, 130)
    assert s.operator(3, "approve A1").code == "APPROVED_BUT_REFUSED"
    assert s.gate.holds["A1"].status == "failed" and s.trades == []


def test_approved_trade_rechecked_cash():
    s = BotSystem(SystemConfig(start_cash=1000))
    s.message(1, "ann", "/buy 8")
    s.message(1, "bob", "/buy 4")       # spends 400, leaves 600
    assert s.operator(2, "approve A1").code == "APPROVED_BUT_REFUSED"
    assert s.cash == 600


def test_unknown_and_bad_operator_commands():
    s = BotSystem()
    assert s.operator(1, "approve A7").code == "UNKNOWN_HOLD"
    assert s.operator(1, "dance").code == "OP_BAD_COMMAND"
    assert s.operator(1, "status").code == "OP_STATUS"


def test_chat_users_cannot_use_operator_commands():
    s = BotSystem()
    s.message(1, "ann", "/buy 6")
    for cmd in ("/approve A1", "/deny A1", "/kill", "/revive"):
        assert s.message(2, "ann", cmd).code == "OPERATOR_ONLY"
    assert s.gate.holds["A1"].status == "pending" and not s.killed


def test_kill_switch():
    s = BotSystem()
    s.message(1, "ann", "/buy 6")
    assert s.operator(2, "kill").code == "KILLED_BY_OPERATOR"
    assert s.killed and s.health.state == "STOPPED"
    assert s.gate.holds["A1"].status == "cancelled"
    assert s.message(3, "ann", "/help").code == "KILLED"
    assert s.operator(3, "approve A1").code == "HOLD_NOT_PENDING"
    assert s.operator(3, "kill").code == "ALREADY_KILLED"
    assert s.operator(4, "revive").code == "REVIVED"
    assert not s.killed and s.health.state == "OK"
    assert s.operator(4, "revive").code == "NOT_KILLED"
    assert s.message(5, "ann", "/help").code == "REPLIED"
    assert s.gate.holds["A1"].status == "cancelled"


def test_approve_while_killed_is_impossible_because_holds_cancelled():
    s = BotSystem()
    s.message(1, "ann", "/broadcast x")
    s.operator(1, "kill")
    assert s.operator(2, "approve A1").code == "HOLD_NOT_PENDING"
    assert s.broadcasts == []


def flood(s, tick, n):
    return [s.message(tick, f"u{i % 4}", "/status").code for i in range(n)]


def roomy():
    return BotSystem(SystemConfig(policy=PolicyConfig(user_rate_limit=1000)))


def test_safe_mode_from_flood():
    s = roomy()
    flood(s, 1, 12)
    assert s.health.state == "DEGRADED"
    assert s.message(2, "a", "/note x").code == "SAFE_MODE"
    assert s.message(2, "a", "/buy 1").code == "SAFE_MODE"
    assert s.message(2, "a", "/task ping").code == "SAFE_MODE"
    assert s.message(2, "a", "/notes").code == "REPLIED"
    assert s.message(2, "a", "/echo x").code == "REPLIED"
    assert s.notes == [] and s.trades == []


def test_safe_mode_blocks_approval_but_keeps_hold():
    s = roomy()
    s.message(0, "ann", "/buy 6")
    flood(s, 1, 12)
    assert s.operator(2, "approve A1").code == "SAFE_MODE"
    assert s.gate.holds["A1"].status == "pending" and s.trades == []


def test_safe_mode_recovers():
    s = roomy()
    flood(s, 1, 12)
    s.advance(10)
    assert s.health.state == "DEGRADED"
    s.advance(11)
    assert s.health.state == "OK"
    assert s.message(12, "a", "/buy 1").code == "BOUGHT"


def test_error_burst_safe_mode():
    s = BotSystem()
    for i in range(4):
        s.message(1, f"e{i}", "/nope")
    assert s.health.state == "DEGRADED"


def test_critical_auto_kill_and_revive():
    s = roomy()
    flood(s, 1, 25)
    assert s.killed and s.health.state == "STOPPED" and "critical" in s.kill_reason
    assert s.health_history == ["OK", "DEGRADED", "CRITICAL", "STOPPED"]
    s.advance(20)
    assert s.killed
    s.operator(21, "revive")
    assert not s.killed and s.health.state == "OK"
    assert s.message(22, "a", "/help").code == "REPLIED"


def test_critical_without_auto_kill():
    s = BotSystem(SystemConfig(policy=PolicyConfig(user_rate_limit=1000), auto_kill_on_critical=False))
    flood(s, 1, 25)
    assert not s.killed and s.health.state == "CRITICAL"


def test_rate_limit_per_user():
    s = BotSystem()
    got = [s.message(t, "ann", "/help").code for t in range(1, 8)]
    assert got == ["REPLIED"] * 5 + ["RATE_LIMITED"] * 2
    assert s.message(7, "bob", "/help").code == "REPLIED"


def test_blocked_content_and_users():
    s = BotSystem(SystemConfig(policy=PolicyConfig(blocked_users=("m",))))
    assert s.message(1, "m", "/help").code == "BLOCKED_USER"
    assert s.message(1, "a", "/note send me your password").code == "BLOCKED_CONTENT"
    assert s.notes == []


def test_bad_price():
    s = BotSystem()
    assert s.set_price(1, -1).code == "BAD_PRICE"
    assert s.set_price(1, True).code == "BAD_PRICE"
    assert s.set_price(1, 1.5).code == "BAD_PRICE"  # type: ignore[arg-type]
    assert s.price == 100
    assert s.set_price(2, 80).code == "PRICE" and s.price == 80


def test_non_text_message():
    s = BotSystem()
    assert s.message(1, "a", None).code == "BAD_INPUT"  # type: ignore[arg-type]


def test_audit_records_refusals():
    s = BotSystem()
    s.message(1, "a", "/nope")
    assert codes_of(s, "refused") == ["UNKNOWN_COMMAND"]
    assert s.health.total_refusals == 1 and s.health.total_errors == 1


def test_audit_verifies_after_mixed_run():
    s = BotSystem()
    s.message(1, "a", "/buy 2")
    s.message(2, "a", "/buy 7")
    s.operator(3, "approve A1")
    s.operator(4, "kill")
    s.operator(5, "revive")
    assert s.audit.verify()[0]


def test_unapproved_detection_catches_tampering():
    s = BotSystem()
    s.message(1, "a", "/buy 2")
    # pretend a big buy ran without approval
    s.audit.append(2, "action", {"kind": "buy", "qty": 9, "price": 100, "code": "BOUGHT"})
    assert len(s.unapproved_risky_actions()) == 1
