"""Interfaces the domain needs from the outside world.

Spec: spec/CONVENTIONS.md section 7. Protocols only -- no implementations, no imports
of concrete libraries. The service depends on these names and nothing else, which is
what makes it testable without spawning a process and liftable into a server later.

Add a port here when a module needs something new; implement it in adapters.py.
"""
from __future__ import annotations

from typing import Protocol


class ClockPort(Protocol):
    """Time is a dependency. Asking for it directly makes a service untestable."""

    def now_iso(self) -> str:
        """Current UTC time, RFC 3339 with a Z suffix."""
        ...


# Example of a second port. Delete if unused.
class HttpPort(Protocol):
    def get_json(self, url: str) -> dict:
        """GET a URL and decode the body as JSON. Raises LegoError on failure."""
        ...
