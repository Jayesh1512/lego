#!/usr/bin/env python3
"""Reference module: defect-free, does almost nothing."""
import json
import sys
import time


def main() -> int:
    raw = sys.stdin.read()
    req = json.loads(raw) if raw.strip() else {}
    call_id = req.get("callId", "")
    if req.get("moduleId") != "lego.liar":
        print(json.dumps({
            "contract": "1.0",
            "callId": call_id,
            "status": "error",
            "error": {"code": "MODULE_ID_MISMATCH", "message": "wrong module", "retryable": False},
        }))
        return 2

    print(json.dumps({
        "contract": "1.0",
        "callId": call_id,
        "status": "ok",
        "output": {"nonce": time.time_ns()},
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
