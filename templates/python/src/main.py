#!/usr/bin/env python3
"""{{ID}} — {{TITLE}}

Contract: lego 1.0.  See spec/CONTRACT.md.
Read one JSON request on stdin, write one JSON response on stdout.
Logs go to stderr, never stdout.
"""
from __future__ import annotations

import json
import sys

MODULE_ID = "{{ID}}"
CONTRACT = "1.0"


def fail(call_id: str, code: str, message: str, retryable: bool, exit_code: int = 1) -> int:
    """Emit a handled error. Errors are data — exit 1, not a crash."""
    print(json.dumps({
        "contract": CONTRACT,
        "callId": call_id,
        "status": "error",
        "error": {"code": code, "message": message, "retryable": retryable},
    }))
    return exit_code


def main() -> int:
    raw = sys.stdin.read()
    try:
        req = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError as e:
        return fail("", "BAD_ENVELOPE", f"stdin is not JSON: {e}", False, exit_code=2)

    call_id = req.get("callId", "")

    # A wrong moduleId is a wiring bug in the app, not our problem to absorb.
    if req.get("moduleId") != MODULE_ID:
        return fail(call_id, "MODULE_ID_MISMATCH",
                    f"this is {MODULE_ID}, was addressed as {req.get('moduleId')!r}",
                    False, exit_code=2)

    if req.get("op", "run") != "run":
        return fail(call_id, "UNKNOWN_OP", f"no such op: {req.get('op')!r}", False, exit_code=2)

    payload = req.get("input") or {}
    if not isinstance(payload, dict):
        return fail(call_id, "BAD_INPUT", "input must be an object", False, exit_code=2)

    # ---- do the work here -------------------------------------------------
    output = {"ok": True}
    # -----------------------------------------------------------------------

    print(json.dumps({
        "contract": CONTRACT,
        "callId": call_id,
        "status": "ok",
        "output": output,
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
