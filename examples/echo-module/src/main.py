#!/usr/bin/env python3
"""Reference module: defect-free, does almost nothing.

Reads the request envelope, echoes the input back inside a fixed shape.
Exists so the conformance validator has a known-good subject.
"""
from __future__ import annotations

import json
import sys


def main() -> int:
    try:
        raw = sys.stdin.read()
        req = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError as e:
        print(json.dumps({
            "contract": "1.0",
            "callId": "",
            "status": "error",
            "error": {"code": "BAD_ENVELOPE", "message": f"stdin is not JSON: {e}",
                      "retryable": False},
        }))
        return 2

    call_id = req.get("callId", "")
    module_id = req.get("moduleId")

    if module_id != "lego.echo":
        print(json.dumps({
            "contract": "1.0",
            "callId": call_id,
            "status": "error",
            "error": {
                "code": "MODULE_ID_MISMATCH",
                "message": f"this is lego.echo, was addressed as {module_id!r}",
                "retryable": False,
            },
        }))
        return 2

    payload = req.get("input") or {}
    if not isinstance(payload, dict):
        print(json.dumps({
            "contract": "1.0",
            "callId": call_id,
            "status": "error",
            "error": {"code": "BAD_INPUT", "message": "input must be an object",
                      "retryable": False},
        }))
        return 2

    print(json.dumps({
        "contract": "1.0",
        "callId": call_id,
        "status": "ok",
        "output": {
            "echoed": payload,
            "keys": sorted(payload.keys()),
        },
        "metrics": {"durationMs": 0},
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
