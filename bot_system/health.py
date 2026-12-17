"""Health monitoring: watches the bot's traffic, errors and refusals, and moves between health states.

SIMULATION ONLY.

States: OK -> DEGRADED -> CRITICAL, plus STOPPED while the kill switch is on.

* A burst of messages from everyone together (a flood) or a burst of errors (bad input, unknown
  commands) moves the bot to DEGRADED.  In DEGRADED the bot is in *safe mode*: it still answers
  read-only commands but takes no action that changes anything.
* A bigger flood moves it to CRITICAL, and the system trips the kill switch by itself.
* When the window is quiet again for ``recover_after`` ticks, DEGRADED goes back to OK.  CRITICAL
  never recovers by itself: only the operator can revive the bot.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

OK = "OK"
DEGRADED = "DEGRADED"
CRITICAL = "CRITICAL"
STOPPED = "STOPPED"


@dataclass
class HealthConfig:
    window: int = 5                 # ticks in the sliding window
    flood_degraded: int = 12        # messages in the window that mean DEGRADED
    flood_critical: int = 25        # messages in the window that mean CRITICAL
    errors_degraded: int = 4        # errors in the window that mean DEGRADED
    recover_after: int = 5          # quiet ticks before DEGRADED goes back to OK


@dataclass
class HealthMonitor:
    cfg: HealthConfig = field(default_factory=HealthConfig)
    state: str = OK
    messages: List[int] = field(default_factory=list)
    errors: List[int] = field(default_factory=list)
    total_messages: int = 0
    total_errors: int = 0
    total_refusals: int = 0
    quiet_since: Optional[int] = None

    def _trim(self, tick: int) -> None:
        self.messages = [t for t in self.messages if tick - t < self.cfg.window]
        self.errors = [t for t in self.errors if tick - t < self.cfg.window]

    def on_message(self, tick: int) -> None:
        self.messages.append(tick)
        self.total_messages += 1

    def on_error(self, tick: int) -> None:
        self.errors.append(tick)
        self.total_errors += 1

    def on_refusal(self) -> None:
        self.total_refusals += 1

    def evaluate(self, tick: int, killed: bool) -> Tuple[str, Optional[str]]:
        """Recompute the state.  Returns (state, reason); reason is set only when the state changed."""
        self._trim(tick)
        old = self.state
        n_msg, n_err = len(self.messages), len(self.errors)
        why = ""
        if killed:
            new = STOPPED
            why = "kill switch is on"
        elif n_msg >= self.cfg.flood_critical:
            new = CRITICAL
            why = f"{n_msg} messages in {self.cfg.window} ticks"
        elif old == CRITICAL:
            new = CRITICAL                     # stays critical until the operator revives it
        elif n_msg >= self.cfg.flood_degraded:
            new = DEGRADED
            why = f"{n_msg} messages in {self.cfg.window} ticks"
        elif n_err >= self.cfg.errors_degraded:
            new = DEGRADED
            why = f"{n_err} errors in {self.cfg.window} ticks"
        elif old == STOPPED:
            new = OK                           # revived, and traffic is normal
            why = "revived"
        elif old == DEGRADED:
            if self.quiet_since is None:
                self.quiet_since = tick
            if tick - self.quiet_since >= self.cfg.recover_after:
                new = OK
                why = "quiet again"
                self.quiet_since = None
            else:
                new = DEGRADED
        else:
            new = OK
        if new == DEGRADED and old != DEGRADED:
            self.quiet_since = None
        self.state = new
        return new, (why if new != old else None)

    @property
    def safe_mode(self) -> bool:
        return self.state == DEGRADED

    def snapshot(self) -> dict:
        return {"state": self.state, "messages": self.total_messages, "errors": self.total_errors,
                "refusals": self.total_refusals, "in_window": len(self.messages),
                "errors_in_window": len(self.errors)}
