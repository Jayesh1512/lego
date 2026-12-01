#!/usr/bin/env python3
"""lego-log — present module log records to a human, with colour.

Usage:
    my-module < request.json 2>&1 >/dev/null | python3 tools/lego_log.py
    python3 tools/lego_log.py --color=always records.jsonl
    python3 tools/lego_log.py --color=never  records.jsonl

Reads JSON Lines from stdin or a file and prints one readable line each.

WHY THIS EXISTS, AND WHY MODULES DO NOT EMIT COLOUR
---------------------------------------------------
Colour is a presentation concern, and this program is the presentation layer. A module
writes plain JSON Lines to stderr (spec/CONVENTIONS.md section 8). It must not embed
ANSI escapes, because:

  * the app aggregates stderr into logs and parses it; escapes are noise there;
  * an escape written before the JSON object makes the line unparseable;
  * a record is data, and data does not carry terminal styling.

So the module stays plain and this viewer adds colour, only when a human is actually
looking at a terminal. Colour is decided once, here: TTY detection, NO_COLOR and
TERM=dumb are honoured, and FORCE_COLOR overrides the lot.

Stdlib only. Never writes to stdout anything but the rendered lines.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

RESET = "\x1b[0m"

# Colour by level. Debug is deliberately dim: it should recede.
LEVEL_STYLES = {
    "debug": ("\x1b[2m", "\x1b[2m"),          # dim grey, dim message
    "info": ("\x1b[36m", ""),                 # cyan label, plain message
    "warn": ("\x1b[33m", ""),                 # yellow
    "error": ("\x1b[1;31m", "\x1b[31m"),      # bold red label, red message
}
LEVEL_LABELS = {"debug": "DEBUG", "info": "INFO", "warn": "WARN", "error": "ERROR"}


def colour_enabled(mode: str) -> bool:
    """Decide once, here. Modules never make this decision."""
    if mode == "always":
        return True
    if mode == "never":
        return False

    # auto
    if os.environ.get("FORCE_COLOR"):
        return True
    if "NO_COLOR" in os.environ:              # presence, even empty, disables
        return False
    if os.environ.get("TERM", "") == "dumb":
        return False
    return sys.stdout.isatty()


def render_record(record: dict, use_colour: bool) -> str:
    level = str(record.get("level", "info")).lower()
    if level not in LEVEL_LABELS:
        level = "info"

    label = LEVEL_LABELS[level]
    ts = str(record.get("ts", ""))
    # Show only the time of day; the date is noise in a single-call log.
    clock = ts[11:23] if len(ts) >= 23 and ts[10] == "T" else ts

    module = str(record.get("module", ""))
    msg = record.get("msg", "")

    # Extra fields: the record's own keys, minus the well-known ones, plus any
    # nested `fields` object a framework logger may add.
    known = {"ts", "level", "msg", "module", "callId", "context", "fields"}
    extras = {k: v for k, v in record.items() if k not in known}
    nested = record.get("fields")
    if isinstance(nested, dict):
        extras.update(nested)

    if use_colour:
        label_style, msg_style = LEVEL_STYLES[level]
        label_text = f"{label_style}{label:<5}{RESET}"
        msg_text = f"{msg_style}{msg}{RESET}" if msg_style else str(msg)
    else:
        label_text = f"{label:<5}"
        msg_text = str(msg)

    parts = [label_text]
    if module:
        parts.append(module)
    parts.append(msg_text)
    if record.get("callId"):
        parts.append(f"callId={record['callId']}")
    for key in sorted(extras):
        value = extras[key]
        parts.append(f"{key}={value if isinstance(value, str) else json.dumps(value, default=str)}")

    return f"{clock:>12}  " + "  ".join(parts)


def main() -> int:
    ap = argparse.ArgumentParser(description="Render module log records for a human.")
    ap.add_argument("path", nargs="?", help="file of JSON Lines; default stdin")
    ap.add_argument("--color", choices=("auto", "always", "never"), default="auto",
                    help="auto = only when stdout is a terminal (default)")
    args = ap.parse_args()

    use_colour = colour_enabled(args.color)

    if args.path:
        try:
            stream = open(args.path, "r", encoding="utf-8")
        except OSError as e:
            print(f"lego-log: {e}", file=sys.stderr)
            return 2
    else:
        stream = sys.stdin

    try:
        for raw in stream:
            line = raw.rstrip("\n")
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                # Runtime chatter (a Python warning, a Node deprecation) is not a log
                # record. Pass it through verbatim rather than hiding it.
                sys.stdout.write(f"{line}\n")
                continue
            if not isinstance(record, dict):
                sys.stdout.write(f"{line}\n")
                continue
            sys.stdout.write(render_record(record, use_colour) + "\n")
    finally:
        if args.path:
            stream.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
