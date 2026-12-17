import pytest

from tests.helpers import ROOT  # noqa: F401
from bot_system.scenarios import SCENARIOS, get, names, run_scenario


def test_enough_scenarios():
    assert len(SCENARIOS) >= 30
    assert names() == list(SCENARIOS)


@pytest.mark.parametrize("name", names())
def test_scenario_matches_expected(name):
    r = run_scenario(get(name))
    assert r.passed, r.failures


@pytest.mark.parametrize("name", names())
def test_scenario_deterministic(name):
    a, b = run_scenario(get(name)), run_scenario(get(name))
    assert a.codes == b.codes
    assert a.system.audit.entries == b.system.audit.entries
    assert a.system.replies == b.system.replies


@pytest.mark.parametrize("name", names())
def test_scenario_audit_and_books(name):
    r = run_scenario(get(name))
    assert r.system.audit.verify()[0]
    assert r.system.books_ok()
    assert r.system.unapproved_risky_actions() == []


def test_unknown_scenario():
    with pytest.raises(KeyError):
        get("nope")
