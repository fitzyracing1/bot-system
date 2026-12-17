import copy
import json
import os

from tests.helpers import ROOT  # noqa: F401
from bot_system.audit import AuditLog, GENESIS, verify_entries


def make(n=5):
    log = AuditLog()
    for i in range(n):
        log.append(i, "kind", {"i": i, "s": "x" * i})
    return log


def test_empty_verifies():
    log = AuditLog()
    assert log.verify()[0] and log.head == GENESIS


def test_chain_links():
    log = make()
    assert log.entries[0]["prev"] == GENESIS
    for a, b in zip(log.entries, log.entries[1:]):
        assert b["prev"] == a["hash"]
    assert log.verify() == (True, None, "5 entries, chain intact")
    assert [e["seq"] for e in log.entries] == [1, 2, 3, 4, 5]


def test_edit_detected():
    e = copy.deepcopy(make().entries)
    e[2]["detail"]["i"] = 99
    ok, seq, _ = verify_entries(e)
    assert not ok and seq == 3


def test_kind_edit_detected():
    e = copy.deepcopy(make().entries)
    e[0]["kind"] = "other"
    assert not verify_entries(e)[0]


def test_delete_detected():
    e = copy.deepcopy(make().entries)
    del e[1]
    assert not verify_entries(e)[0]


def test_reorder_detected():
    e = copy.deepcopy(make().entries)
    e[1], e[3] = e[3], e[1]
    assert not verify_entries(e)[0]


def test_insert_detected():
    e = copy.deepcopy(make().entries)
    e.insert(2, copy.deepcopy(e[2]))
    assert not verify_entries(e)[0]


def test_truncating_tail_is_not_detected_known_limit():
    # a hash chain alone cannot show that later entries were cut off
    e = copy.deepcopy(make().entries)[:-1]
    assert verify_entries(e)[0]


def test_dump_and_load(tmp_path):
    log = make()
    p = os.path.join(tmp_path, "log.jsonl")
    assert log.dump(p) > 0
    back = AuditLog.load(p)
    assert back.entries == log.entries and back.head == log.head and back.verify()[0]
    assert len(log.to_jsonl().splitlines()) == 5


def test_detail_is_json_copy():
    log = AuditLog()
    d = {"a": [1, 2]}
    e = log.append(0, "k", d)
    d["a"].append(3)
    assert e["detail"]["a"] == [1, 2]
    json.dumps(log.entries)


def test_of_kind():
    log = AuditLog()
    log.append(0, "a")
    log.append(1, "b")
    log.append(2, "a")
    assert len(log.of_kind("a")) == 2
