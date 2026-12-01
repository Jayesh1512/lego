"""Concrete implementations of the ports.

Spec: spec/CONVENTIONS.md section 7. This is the only layer allowed to touch the
network, the disk, or the clock -- and therefore the only layer whose behaviour has to
match `effects` in lego.json. Keep it thin: parse and translate, do not decide.
"""
from __future__ import annotations

import datetime


class SystemClock:
    """The real clock. Tests pass a FakeClock instead."""

    def now_iso(self) -> str:
        return (datetime.datetime.now(datetime.timezone.utc)
                .isoformat(timespec="milliseconds").replace("+00:00", "Z"))


class FakeClock:
    """A clock frozen at a chosen instant. Ships so tests do not reach for patching."""

    def __init__(self, fixed: str = "2026-01-01T00:00:00.000Z"):
        self.fixed = fixed

    def now_iso(self) -> str:
        return self.fixed
