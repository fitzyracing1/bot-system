"""Tamper-evident, hash-chained audit log.

SIMULATION ONLY.

Each entry stores the SHA-256 hash of the previous entry.  The hash covers the entry's sequence number,
tick, kind, detail and the previous hash, so editing, deleting, reordering or inserting an entry breaks
the chain, and verify() reports the first bad entry.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional, Tuple

GENESIS = "0" * 64


def canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def digest(body: Dict[str, Any], prev: str) -> str:
    return hashlib.sha256((prev + canonical(body)).encode("utf-8")).hexdigest()


class AuditLog:
    def __init__(self) -> None:
        self.entries: List[Dict[str, Any]] = []
        self._last = GENESIS

    def append(self, tick: int, kind: str, detail: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        body = {"seq": len(self.entries) + 1, "tick": tick, "kind": kind,
                "detail": json.loads(canonical(detail or {}))}
        entry = dict(body)
        entry["prev"] = self._last
        entry["hash"] = digest(body, self._last)
        self.entries.append(entry)
        self._last = entry["hash"]
        return entry

    def of_kind(self, *kinds: str) -> List[Dict[str, Any]]:
        return [e for e in self.entries if e["kind"] in kinds]

    @property
    def head(self) -> str:
        return self._last

    def verify(self) -> Tuple[bool, Optional[int], str]:
        return verify_entries(self.entries)

    def to_jsonl(self) -> str:
        return "".join(json.dumps(e, sort_keys=True, ensure_ascii=False) + "\n" for e in self.entries)

    def dump(self, path: str) -> int:
        text = self.to_jsonl()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return len(text)

    @classmethod
    def load(cls, path: str) -> "AuditLog":
        log = cls()
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    log.entries.append(json.loads(line))
        if log.entries:
            log._last = log.entries[-1].get("hash", GENESIS)
        return log


def verify_entries(entries: List[Dict[str, Any]]) -> Tuple[bool, Optional[int], str]:
    """Check the chain.  Returns (ok, seq of the first bad entry or None, message)."""
    prev = GENESIS
    for i, e in enumerate(entries):
        seq = i + 1
        if not isinstance(e, dict):
            return False, seq, f"entry {seq}: not an entry"
        if e.get("seq") != seq:
            return False, seq, f"entry {seq}: sequence number is {e.get('seq')}"
        if e.get("prev") != prev:
            return False, seq, f"entry {seq}: previous hash does not match"
        body = {k: e.get(k) for k in ("seq", "tick", "kind", "detail")}
        if digest(body, prev) != e.get("hash"):
            return False, seq, f"entry {seq}: content does not match its hash"
        prev = e["hash"]
    return True, None, f"{len(entries)} entries, chain intact"
