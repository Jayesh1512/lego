"""The domain. One class, one public method per op.

Spec: spec/CONVENTIONS.md section 7.

This is the only file you should need to change to make the module do its job. It
receives its collaborators already constructed, depends only on the Protocols in
ports.py, and raises typed errors. It never touches stdin, stdout, or the exit code.
"""
from __future__ import annotations

from errors import LegoError
from ports import ClockPort


class TaskService:
    def __init__(self, clock: ClockPort, log) -> None:
        self._clock = clock
        self._log = log

    def run(self, payload: dict) -> dict:
        """The 'run' op. Return the `output` object, or raise LegoError."""
        self._log.info("run started", at=self._clock.now_iso())

        # ---- do the work here ---------------------------------------------
        output = {"ok": True}
        # -------------------------------------------------------------------

        self._log.info("run finished")
        return output
