"""Structured logging. stderr only, JSON Lines.

Spec: spec/CONVENTIONS.md section 8. Nothing here may write to stdout: stdout is the
response channel, and one stray line destroys the envelope the app is waiting for.
"""
from __future__ import annotations

import datetime
import json
import os
import sys

LEVELS = {"debug": 10, "info": 20, "warn": 30, "error": 40}

# Key names that are redacted automatically. Do not rely on this alone -- never
# pass a secret to a logger in the first place.
REDACT_KEYS = ("password", "token", "secret", "authorization", "cookie", "apikey")

MAX_RECORDS = 1000     # per call; protects against a runaway loop
MAX_STRING = 4000      # per value; protects the app's log pipeline


def _redact(value):
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if any(r in str(key).lower() for r in REDACT_KEYS):
                out[key] = "[redacted]"
            else:
                out[key] = _redact(item)
        return out
    if isinstance(value, (list, tuple)):
        return [_redact(item) for item in value]
    if isinstance(value, str) and len(value) > MAX_STRING:
        return value[:MAX_STRING] + f"...[{len(value)} chars]"
    return value


class Logger:
    """One instance per call. Carry the callId so every line is correlatable."""

    def __init__(self, module_id: str, call_id: str = "", level: str | None = None,
                 stream=None):
        self.module_id = module_id
        self.call_id = call_id
        self._stream = stream if stream is not None else sys.stderr
        configured = level or os.environ.get("LEGO_LOG_LEVEL", "info")
        self._threshold = LEVELS.get(str(configured).lower(), LEVELS["info"])
        self._written = 0

    # -- public API --------------------------------------------------------
    def debug(self, msg: str, **fields) -> None:
        self._emit("debug", msg, fields)

    def info(self, msg: str, **fields) -> None:
        self._emit("info", msg, fields)

    def warn(self, msg: str, **fields) -> None:
        self._emit("warn", msg, fields)

    def error(self, msg: str, **fields) -> None:
        self._emit("error", msg, fields)

    def child(self, **fields) -> "Logger":
        """A logger with fixed extra fields, sharing the same budget and stream."""
        clone = Logger(self.module_id, self.call_id, level="debug", stream=self._stream)
        clone._threshold = self._threshold
        clone._fixed = {**getattr(self, "_fixed", {}), **fields}
        clone._written = self._written
        return clone

    # -- internals ---------------------------------------------------------
    def _emit(self, level: str, msg: str, fields: dict) -> None:
        if LEVELS[level] < self._threshold or self._written >= MAX_RECORDS:
            return
        record = {
            "ts": datetime.datetime.now(datetime.timezone.utc)
                  .isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "level": level,
            "msg": msg,
            "module": self.module_id,
        }
        if self.call_id:
            record["callId"] = self.call_id
        record.update(getattr(self, "_fixed", {}))
        record.update(_redact(fields))
        try:
            self._stream.write(json.dumps(record, separators=(",", ":"), default=str) + "\n")
            self._stream.flush()
            self._written += 1
        except Exception:
            # Logging must never change behaviour. A broken stderr is not a failed call.
            pass


class NullLogger(Logger):
    """Discards everything. Useful in tests and when a caller passes no logger."""

    def __init__(self) -> None:
        super().__init__("", "")
        self._threshold = 999

    def _emit(self, level: str, msg: str, fields: dict) -> None:
        return
