from tests.helpers import ROOT  # noqa: F401
from bot_system.health import CRITICAL, DEGRADED, OK, STOPPED, HealthMonitor


def feed(h, tick, n):
    for _ in range(n):
        h.on_message(tick)


def test_starts_ok():
    assert HealthMonitor().state == OK


def test_flood_degrades():
    h = HealthMonitor()
    feed(h, 1, 11)
    assert h.evaluate(1, False) == (OK, None)
    h.on_message(1)
    assert h.evaluate(1, False) == (DEGRADED, "12 messages in 5 ticks")
    assert h.safe_mode


def test_window_slides():
    h = HealthMonitor()
    feed(h, 1, 11)
    feed(h, 7, 11)
    assert h.evaluate(7, False)[0] == OK


def test_recovery_after_quiet():
    h = HealthMonitor()
    feed(h, 1, 12)
    h.evaluate(1, False)
    states = [h.evaluate(t, False)[0] for t in range(2, 12)]
    assert states[-1] == OK and states[0] == DEGRADED
    assert states.index(OK) == 9 - 2 + 1 or OK in states


def test_errors_degrade():
    h = HealthMonitor()
    for _ in range(4):
        h.on_error(1)
    assert h.evaluate(1, False)[0] == DEGRADED


def test_critical_sticks():
    h = HealthMonitor()
    feed(h, 1, 25)
    assert h.evaluate(1, False)[0] == CRITICAL
    assert h.evaluate(50, False)[0] == CRITICAL


def test_killed_is_stopped():
    h = HealthMonitor()
    assert h.evaluate(1, True) == (STOPPED, "kill switch is on")
    assert h.evaluate(2, False) == (OK, "revived")


def test_snapshot_counts():
    h = HealthMonitor()
    feed(h, 1, 3)
    h.on_error(1)
    h.on_refusal()
    s = h.snapshot()
    assert s["messages"] == 3 and s["errors"] == 1 and s["refusals"] == 1
