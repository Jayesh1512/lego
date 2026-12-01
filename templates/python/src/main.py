#!/usr/bin/env python3
"""{{ID}} — {{TITLE}}

Contract: lego 1.0. See spec/CONTRACT.md and spec/CONVENTIONS.md section 7.

THE BOUNDARY. Reads one JSON request from stdin, dispatches one op, writes one JSON
response to stdout. It contains no domain logic: when you add a behaviour it goes in
service.py, not here. Everything below is plumbing you should rarely touch.
"""
from __future__ import annotations

import json
import sys

from adapters import SystemClock
from errors import LegoError, UsageError
from log import Logger
from service import TaskService
from wire import RunInput, validate_input, validate_output

MODULE_ID = "{{ID}}"
CONTRACT = "1.0"


def emit(envelope: dict, exit_code: int) -> int:
    """Write the response envelope and set the exit code.

    stdout is the response channel: this is the only thing allowed to write to it.
    """
    sys.stdout.write(json.dumps(envelope) + "\n")
    sys.stdout.flush()
    return exit_code


def error_envelope(call_id: str, err: LegoError) -> dict:
    return {
        "contract": CONTRACT,
        "callId": call_id,
        "status": "error",
        "error": err.to_dict(),
    }


def main() -> int:
    raw = sys.stdin.read()
    try:
        req = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError as e:
        return emit(error_envelope("", UsageError(
            "BAD_ENVELOPE", f"stdin is not JSON: {e}")), 2)

    if not isinstance(req, dict):
        return emit(error_envelope("", UsageError(
            "BAD_ENVELOPE", "the request must be a JSON object")), 2)

    call_id = req.get("callId", "")

    # Logging is available as soon as the envelope is readable, so that even a
    # caller mistake is diagnosable from stderr.
    context = req.get("context")
    if not isinstance(context, dict):
        context = {}
    env = context.get("env")
    if not isinstance(env, dict):
        env = {}
    log = Logger(MODULE_ID, call_id, level=env.get("LEGO_LOG_LEVEL"))

    # A wrong moduleId is a wiring bug in the app, not ours to absorb.
    if req.get("moduleId") != MODULE_ID:
        err = UsageError("MODULE_ID_MISMATCH",
                         f"this is {MODULE_ID}, was addressed as {req.get('moduleId')!r}")
        log.warn("addressed as the wrong module", addressed_as=req.get("moduleId"))
        return emit(error_envelope(call_id, err), 2)

    op = req.get("op", "run")
    if op != "run":
        err = UsageError("UNKNOWN_OP", f"no such op: {op!r}")
        log.warn("unknown op requested", op=op)
        return emit(error_envelope(call_id, err), 2)

    payload = req.get("input") or {}
    if not isinstance(payload, dict):
        err = UsageError("BAD_INPUT", "input must be an object")
        log.warn("input was not an object")
        return emit(error_envelope(call_id, err), 2)

    # Type safety at the boundary: the same JSON Schema the app validates against,
    # checked here so a wrong shape fails with a report instead of a KeyError.
    problems = validate_input(op, payload)
    if problems:
        err = UsageError("BAD_INPUT",
                         f"input does not satisfy schemas/{op}.input.json",
                         details={"problems": problems[:10]})
        log.warn("input failed schema validation", problems=problems[:5])
        return emit(error_envelope(call_id, err), 2)

    # Construct the adapters at the edge and inject them. This is the only place
    # that decides which concrete implementation the domain gets.
    service = TaskService(clock=SystemClock(), log=log)

    typed: RunInput = payload  # type: ignore[assignment]

    try:
        output = service.run(typed)
    except UsageError as err:
        log.warn("usage error", code=err.code, message=err.message)
        return emit(error_envelope(call_id, err), 2)
    except LegoError as err:
        # Errors are data: the module handled this, so exit 1 and say so.
        log.error("run failed", code=err.code, message=err.message,
                  retryable=err.retryable)
        return emit(error_envelope(call_id, err), 1)
    except Exception as err:  # noqa: BLE001 - the boundary must not leak a traceback
        # We caught it, so we can describe it: this is a handled failure, not a crash.
        log.error("unhandled exception", error_type=type(err).__name__, message=str(err))
        return emit(error_envelope(call_id, LegoError(
            "INTERNAL", str(err), retryable=False)), 1)

    # Self-check before replying: a module that returns off-schema output is broken,
    # and it is better to say so than to hand the app a valid-looking envelope.
    problems = validate_output(op, output)
    if problems:
        log.error("output does not satisfy its own schema", problems=problems[:5])
        return emit(error_envelope(call_id, LegoError(
            "INTERNAL", f"output does not satisfy schemas/{op}.output.json",
            retryable=False, details={"problems": problems[:10]})), 1)

    return emit({
        "contract": CONTRACT,
        "callId": call_id,
        "status": "ok",
        "output": output,
    }, 0)


if __name__ == "__main__":
    sys.exit(main())
