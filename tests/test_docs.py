import ast
import re
import sys

from tests.helpers import ROOT, all_files, read  # noqa: F401
from bot_system.scenarios import names


def test_readme_says_simulation_only():
    text = read("README.md")
    assert "Simulation only" in text
    assert "system on a bot" in text.lower()
    assert "system on an agent" in text.lower()


def test_readme_lists_every_scenario():
    text = read("README.md")
    for n in names():
        assert f"`{n}`" in text, n


def test_license_is_mit():
    text = read("LICENSE")
    assert text.startswith("MIT License") and "Copyright (c) 2026 Joshua Almeida" in text


def test_pyproject():
    text = read("pyproject.toml")
    assert 'name = "bot-system"' in text and "MIT" in text and "bot_system.cli:main" in text


def test_gitignore():
    assert "artifacts/" in read(".gitignore")


def test_demo_end_line_documented():
    assert "Checks: N/N passed -> PASS" in read("README.md")


def test_no_token_like_strings():
    bad = re.compile("(" + "|".join(["xo" + "x[abp]-", "gh" + "p_", "gh" + "o_", "github" + "_pat_",
                                     "AK" + "IA[0-9A-Z]{12}", "-----" + "BEGIN", "s" + "k-[A-Za-z0-9]{20}",
                                     "xai" + "-[A-Za-z0-9]{10}"]) + ")")
    for f in all_files():
        if f.endswith((".py", ".md", ".toml", ".txt", ".jsonl")) or f == "LICENSE":
            assert not bad.search(read(f)), f


def test_standard_library_only_and_no_network():
    std = set(sys.stdlib_module_names)
    for f in all_files():
        if f.startswith("bot_system/") and f.endswith(".py"):
            for node in ast.walk(ast.parse(read(f))):
                if isinstance(node, ast.Import):
                    mods = [x.name.split(".")[0] for x in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    mods = [node.module.split(".")[0]]
                else:
                    continue
                for m in mods:
                    assert m in std or m == "bot_system", (f, m)
                    assert m not in {"socket", "urllib", "http", "ssl", "asyncio"}, (f, m)
