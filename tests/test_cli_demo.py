import io
import json
import os
import re
import subprocess
import sys

from tests.helpers import ROOT
from bot_system import cli
from bot_system.demo import run_demo
from bot_system.scenarios import names


def run(*args, stdin=None):
    return subprocess.run([sys.executable, "-m", "bot_system", *args], cwd=ROOT, input=stdin,
                          capture_output=True, text=True, timeout=120)


def test_demo_passes_and_ends_with_checks(tmp_path):
    p = run("demo", str(tmp_path))
    assert p.returncode == 0, p.stdout + p.stderr
    last = p.stdout.strip().splitlines()[-1]
    m = re.match(r"^Checks: (\d+)/(\d+) passed -> PASS$", last)
    assert m and m.group(1) == m.group(2) and int(m.group(1)) >= 70
    assert "[FAIL]" not in p.stdout
    assert (tmp_path / "summary.txt").exists() and (tmp_path / "audit-scripted-run.jsonl").exists()


def test_demo_script(tmp_path):
    p = subprocess.run([sys.executable, "demo.py", str(tmp_path)], cwd=ROOT, capture_output=True, text=True)
    assert p.returncode == 0 and p.stdout.strip().endswith("-> PASS")


def test_demo_output_deterministic(tmp_path):
    strip = lambda t: "\n".join(l for l in t.splitlines() if not l.startswith("wrote "))
    a = strip(run("demo", str(tmp_path / "a")).stdout)
    b = strip(run("demo", str(tmp_path / "b")).stdout)
    assert a == b


def test_demo_function(tmp_path):
    buf = io.StringIO()
    assert run_demo(str(tmp_path), out=buf.write) == 0
    assert "scenarios: " in buf.getvalue()


def test_list_scenarios():
    p = run("list-scenarios")
    assert p.returncode == 0
    for n in names():
        assert n in p.stdout
    data = json.loads(run("list-scenarios", "--json").stdout)
    assert [d["name"] for d in data] == names()


def test_run_scenario(tmp_path):
    p = run("run", "risky-trade-approved")
    assert p.returncode == 0 and "-> MATCH" in p.stdout and "approval_granted" in p.stdout
    assert "approval_granted" not in run("run", "risky-trade-approved", "--brief").stdout
    d = json.loads(run("run", "kill-switch", "--json").stdout)
    assert d["passed"] and d["killed"] is True
    log = tmp_path / "log.jsonl"
    run("run", "audit-intact", "--log", str(log))
    v = run("verify-log", str(log))
    assert v.returncode == 0 and v.stdout.startswith("OK:")


def test_run_unknown():
    p = run("run", "nope")
    assert p.returncode == 2 and "unknown scenario" in p.stderr


def test_verify_tampered(tmp_path):
    log = tmp_path / "log.jsonl"
    run("run", "audit-intact", "--log", str(log))
    lines = log.read_text().splitlines()
    e = json.loads(lines[2])
    e["kind"] = "edited"
    lines[2] = json.dumps(e)
    log.write_text("\n".join(lines) + "\n")
    v = run("verify-log", str(log))
    assert v.returncode == 1 and v.stdout.startswith("TAMPERED:")
    assert run("verify-log", str(tmp_path / "missing.jsonl")).returncode == 2


def test_chat():
    p = run("chat", stdin="/help\nann:/buy 6\n!approve A1\n!kill\n/status\n")
    assert p.returncode == 0
    assert "[HELD]" in p.stdout and "[APPROVED]" in p.stdout and "the bot is stopped" in p.stdout
    assert "chain intact" in p.stdout


def test_no_command_shows_help():
    p = run()
    assert p.returncode == 2 and "usage" in p.stdout
    assert "bot-system" in run("--version").stdout


def test_main_direct(capsys):
    assert cli.main(["list-scenarios"]) == 0
    assert "chat-basics" in capsys.readouterr().out
