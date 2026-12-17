from tests.helpers import ROOT  # noqa: F401
from bot_system.bot import parse_chat
from bot_system.policy import ALLOW, HOLD, REFUSE, Policy, PolicyConfig


def test_sender_ok():
    assert Policy().check_sender("ann", "/help", 1) is None


def test_blocked_and_allow_list():
    p = Policy(PolicyConfig(blocked_users=("m",), allowed_users=("ann",)))
    assert p.check_sender("m", "x", 1).code == "BLOCKED_USER"
    assert p.check_sender("zed", "x", 1).code == "NOT_ALLOWED"
    assert p.check_sender("ann", "x", 1) is None


def test_blocked_content_case_insensitive():
    d = Policy().check_sender("ann", "/echo FREE CRYPTO GIVEAWAY", 1)
    assert d.code == "BLOCKED_CONTENT"


def test_rate_limit_window():
    p = Policy()
    codes = [p.check_sender("ann", "x", t) for t in range(1, 7)]
    assert [c is None for c in codes] == [True] * 5 + [False]
    assert codes[-1].code == "RATE_LIMITED"
    assert p.check_sender("bob", "x", 6) is None
    assert p.check_sender("ann", "x", 17) is None


def test_small_trade_allowed():
    d = Policy().check_intent(parse_chat("/buy 4"), 100, 10_000, 0, 0)
    assert d.verdict == ALLOW


def test_risky_trade_held_at_threshold():
    assert Policy().check_intent(parse_chat("/buy 5"), 100, 10_000, 0, 0).verdict == HOLD
    assert Policy().check_intent(parse_chat("/buy 4"), 125, 10_000, 0, 0).verdict == HOLD


def test_trade_refusals():
    p = Policy()
    assert p.check_intent(parse_chat("/buy 51"), 100, 10_000, 0, 0).code == "OVER_MAX_TRADE"
    assert p.check_intent(parse_chat("/buy 40"), 100, 1_000, 0, 0).code == "INSUFFICIENT_CASH"
    assert p.check_intent(parse_chat("/buy 3"), 100, 10_000, 99, 0).code == "POSITION_LIMIT"
    assert p.check_intent(parse_chat("/sell 3"), 100, 10_000, 2, 0).code == "INSUFFICIENT_POSITION"
    assert p.check_intent(parse_chat("/sell 6"), 100, 10_000, 6, 0).verdict == HOLD


def test_broadcast_and_delete_need_approval():
    p = Policy()
    assert p.check_intent(parse_chat("/broadcast hi"), 100, 0, 0, 0).verdict == HOLD
    assert p.check_intent(parse_chat("/delete notes"), 100, 0, 0, 0).verdict == HOLD
    off = Policy(PolicyConfig(allow_broadcast=False, allow_delete=False))
    assert off.check_intent(parse_chat("/broadcast hi"), 100, 0, 0, 0).code == "BROADCAST_DISABLED"
    assert off.check_intent(parse_chat("/delete notes"), 100, 0, 0, 0).code == "DELETE_DISABLED"


def test_notes_full():
    assert Policy(PolicyConfig(max_notes=2)).check_intent(parse_chat("/note x"), 100, 0, 0, 2).code == "NOTES_FULL"


def test_recheck_turns_hold_into_allow():
    assert Policy().recheck_execution(parse_chat("/buy 5"), 100, 10_000, 0).verdict == ALLOW
    assert Policy().recheck_execution(parse_chat("/buy 5"), 100, 100, 0).verdict == REFUSE
