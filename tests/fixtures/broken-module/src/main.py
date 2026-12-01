#!/usr/bin/env python3
"""Deliberately broken. The validator must reject this module.

Violations: id has no dotted namespace, version is not semver, contract major
is 0, command is a shell string not an argv array, no 'run' op, unknown kind,
bad wiring tokens, no effects block, and it writes log noise to stdout.
"""
import json
import sys

sys.stdin.read()
print("starting up...")
print(json.dumps({
    "contract": "0.9",
    "callId": "wrong",
    "status": "ok",
    "output": {"fine": True},
}))
