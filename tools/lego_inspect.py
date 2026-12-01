#!/usr/bin/env python3
"""lego-inspect — list what a module can do, and what a workspace contains.

Usage:
    python3 tools/lego_inspect.py <module-dir>              # describe one module
    python3 tools/lego_inspect.py <dir> [<dir> ...]         # every module found
    python3 tools/lego_inspect.py . --brief                 # table only
    python3 tools/lego_inspect.py . --json                  # machine-readable
    python3 tools/lego_inspect.py . --check                 # also run conformance

A module's functionality is its `ops` in `lego.json`. Everything else about the module
is metadata around that surface: what data it takes in and hands out, what it touches,
how it is run. This tool reports all of it, for one module or for a whole tree.

`--json` is the form a composer consumes: it needs to know which modules exist, which
ops they expose, and which data tokens they produce and consume, without loading any
module's code.

Nothing here executes a module unless you pass --check, which runs the conformance
validator. Without it, this is a pure read of `lego.json`.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

SKIP_DIRS = {"node_modules", "dist", ".git", "__pycache__", ".venv", "venv", ".idea"}
WIRE_NAMES = {"python": "wire.py", "ts": "wire.ts", "js": "wire.js"}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def find_manifests(paths: list[str]) -> list[str]:
    """Every lego.json at or under the given paths, in a stable order."""
    found: list[str] = []
    for path in paths:
        path = os.path.abspath(path)
        if os.path.isfile(path) and os.path.basename(path) == "lego.json":
            found.append(path)
            continue
        if os.path.isfile(os.path.join(path, "lego.json")):
            found.append(os.path.join(path, "lego.json"))
            continue
        if not os.path.isdir(path):
            continue
        for dirpath, dirnames, filenames in os.walk(path):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
            if "lego.json" in filenames:
                found.append(os.path.join(dirpath, "lego.json"))
    # de-duplicate, preserve order
    seen: set = set()
    unique = []
    for m in found:
        real = os.path.realpath(m)
        if real not in seen:
            seen.add(real)
            unique.append(m)
    return unique


def type_summary(schema) -> str:
    """A one-line description of an object schema's properties."""
    if not isinstance(schema, dict):
        return "(no schema)"
    props = schema.get("properties")
    if not isinstance(props, dict) or not props:
        extra = schema.get("additionalProperties")
        return "(any object)" if extra is not False else "(no properties)"
    required = set(schema.get("required") or [])
    parts = []
    for name in sorted(props):
        t = props[name].get("type") if isinstance(props[name], dict) else None
        if isinstance(t, list):
            t = "|".join(str(x) for x in t)
        parts.append(f"{name}: {t or 'any'}{'' if name in required else '?'}")
    return ", ".join(parts)


def wire_state(module_dir: str) -> tuple[str | None, bool]:
    """(generated-types filename, is it current?) — None when there is none."""
    for name in WIRE_NAMES.values():
        if os.path.isfile(os.path.join(module_dir, "src", name)):
            tool = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lego_types.py")
            try:
                proc = subprocess.run(
                    [sys.executable, tool, module_dir, "--check"],
                    capture_output=True, text=True, timeout=60)
                return name, proc.returncode == 0
            except (OSError, subprocess.SubprocessError):
                return name, False
    return None, False


def conforms(module_dir: str) -> str:
    tool = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lego_conform.py")
    try:
        proc = subprocess.run(
            [sys.executable, tool, module_dir, "--json"],
            capture_output=True, text=True, timeout=180)
        if not proc.stdout.strip():
            return "error"
        report = json.loads(proc.stdout)
        if report.get("conforms"):
            return "conforms"
        return f"{len(report.get('failures', []))} failure(s)"
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        return "error"


# ---------------------------------------------------------------------------
# describing one module
# ---------------------------------------------------------------------------

def describe(manifest_path: str, check: bool) -> dict:
    """Everything a consumer needs to know about one module. Never executes it."""
    module_dir = os.path.dirname(manifest_path)
    entry: dict = {
        "manifest": os.path.relpath(manifest_path, os.getcwd()),
        "dir": module_dir,
        "ok": False,
    }
    try:
        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        entry["error"] = f"cannot read manifest: {e}"
        return entry

    # A template is not a module until it is scaffolded: its manifest still carries
    # {{PLACEHOLDERS}}. Say so rather than listing "{{ID}}" as if it were real.
    is_template = "{{" in json.dumps(manifest)
    raw_id = manifest.get("id")

    entry.update({
        "ok": True,
        "template": is_template,
        "id": raw_id,
        "version": manifest.get("version"),
        "contract": manifest.get("contract"),
        "kind": manifest.get("kind"),
        "title": manifest.get("title"),
        "description": manifest.get("description", ""),
        "consumes": manifest.get("kindConsumes") or [],
        "produces": manifest.get("kindProduces") or [],
        "effects": manifest.get("effects") or {},
        "command": manifest.get("command") or [],
        "nondeterministic": bool(manifest.get("nondeterministic")),
        "limits": manifest.get("limits") or {},
        "build": manifest.get("build") or {},
    })

    capabilities = []
    for op_name, spec in sorted((manifest.get("ops") or {}).items()):
        if not isinstance(spec, dict):
            continue
        capability = {
            "op": op_name,
            "description": spec.get("description", ""),
            "idempotent": bool(spec.get("idempotent")),
            "input": spec.get("inputSchema"),
            "output": spec.get("outputSchema"),
        }
        for direction, key in (("input", "input"), ("output", "output")):
            rel = capability.get(key)
            if isinstance(rel, str):
                schema_path = os.path.join(module_dir, rel)
                try:
                    with open(schema_path, "r", encoding="utf-8") as f:
                        capability[f"{direction}_summary"] = type_summary(json.load(f))
                except (OSError, json.JSONDecodeError) as e:
                    capability[f"{direction}_summary"] = f"(unreadable: {e})"
            else:
                capability[f"{direction}_summary"] = "(not declared)"
        capabilities.append(capability)
    entry["capabilities"] = capabilities

    name, current = wire_state(module_dir)
    entry["types"] = {"file": f"src/{name}" if name else None, "current": current}

    if check:
        entry["conformance"] = conforms(module_dir)
    return entry


# ---------------------------------------------------------------------------
# rendering
# ---------------------------------------------------------------------------

def render_list(entries: list[dict]) -> str:
    rows = [("MODULE", "VERSION", "KIND", "OPS", "CONSUMES", "PRODUCES", "EFFECTS")]
    for e in entries:
        if not e.get("ok"):
            rows.append((e.get("manifest", "?"), "-", "INVALID", "-", "-", "-", "-"))
            continue
        effects = e.get("effects") or {}
        flags = []
        if effects.get("destructive"):
            flags.append("destructive")
        if effects.get("reads"):
            flags.append(f"r{len(effects['reads'])}")
        if effects.get("writes"):
            flags.append(f"w{len(effects['writes'])}")
        label = str(e.get("id"))
        if e.get("template"):
            label = f"{os.path.basename(e['dir'])} (template)"
        rows.append((
            label,
            str(e.get("version")),
            str(e.get("kind")),
            ",".join(c["op"] for c in e.get("capabilities", [])) or "-",
            ",".join(e.get("consumes") or []) or "-",
            ",".join(e.get("produces") or []) or "-",
            " ".join(flags) or "-",
        ))

    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    out = []
    for index, row in enumerate(rows):
        out.append("  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)))
        if index == 0:
            out.append("  ".join("-" * w for w in widths))
    return "\n".join(out)


def render_detail(entry: dict) -> str:
    if not entry.get("ok"):
        return f"{entry.get('manifest')}\n  ERROR: {entry.get('error')}"

    label = entry["id"]
    if entry.get("template"):
        label = f"{os.path.basename(entry['dir'])}  (template, unrendered)"
    lines = [f"{label}  {entry['version']}  (contract {entry['contract']})"
             f"  kind={entry['kind']}"]
    if entry.get("title"):
        lines.append(f"  {entry['title']}")
    if entry.get("description"):
        lines.append(f"  {entry['description']}")
    lines.append(f"  {entry['manifest']}")

    lines.append("")
    lines.append("  CAPABILITIES  (the ops this module exposes)")
    for cap in entry.get("capabilities") or []:
        flags = []
        if cap.get("idempotent"):
            flags.append("idempotent")
        suffix = f"  [{', '.join(flags)}]" if flags else ""
        lines.append(f"    {cap['op']}{suffix}")
        if cap.get("description"):
            lines.append(f"      {cap['description']}")
        lines.append(f"      in   {cap['input']}  ({cap['input_summary']})")
        lines.append(f"      out  {cap['output']}  ({cap['output_summary']})")
    if not entry.get("capabilities"):
        lines.append("    (none declared — a module must expose at least 'run')")

    lines.append("")
    lines.append("  WIRING  (how it plugs into other modules)")
    lines.append(f"    consumes  {', '.join(entry['consumes']) or '-'}")
    lines.append(f"    produces  {', '.join(entry['produces']) or '-'}")

    effects = entry.get("effects") or {}
    lines.append("")
    lines.append("  EFFECTS")
    lines.append(f"    reads        {', '.join(effects.get('reads') or []) or '-'}")
    lines.append(f"    writes       {', '.join(effects.get('writes') or []) or '-'}")
    lines.append(f"    destructive  {'yes' if effects.get('destructive') else 'no'}")

    limits = entry.get("limits") or {}
    lines.append("")
    lines.append("  RUNTIME")
    lines.append(f"    command        {' '.join(entry['command'])}")
    if entry.get("build"):
        build = entry["build"]
        lines.append(f"    build          {' '.join(build.get('command') or [])}"
                     + (f" && {' '.join(build.get('then') or [])}" if build.get("then") else ""))
    lines.append(f"    timeout        {limits.get('timeoutMs', 'unset')} ms")
    lines.append(f"    deterministic  {'no' if entry['nondeterministic'] else 'yes'}")
    types = entry.get("types") or {}
    if types.get("file"):
        lines.append(f"    types          {types['file']}"
                     + ("" if types.get("current") else "  STALE"))
    else:
        lines.append("    types          none generated")
    if entry.get("conformance"):
        lines.append(f"    conformance    {entry['conformance']}")

    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="List what a module — or a workspace — can do.")
    ap.add_argument("paths", nargs="*", default=["."],
                    help="module directories, or trees to search (default: .)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--brief", action="store_true", help="summary table only")
    ap.add_argument("--check", action="store_true",
                    help="also run the conformance validator (executes each module)")
    args = ap.parse_args()

    paths = args.paths or ["."]
    manifests = find_manifests(paths)
    if not manifests:
        print(f"lego-inspect: no lego.json found under {', '.join(paths)}", file=sys.stderr)
        return 2

    entries = [describe(m, args.check) for m in manifests]

    if args.json:
        print(json.dumps(entries, indent=2))
        return 0

    if len(entries) > 1:
        print(render_list(entries))
        if args.brief:
            return 0
        print()

    if args.brief:
        if len(entries) == 1:
            print(render_list(entries))
        return 0

    for index, entry in enumerate(entries):
        if index:
            print()
        print(render_detail(entry))
    return 0


if __name__ == "__main__":
    sys.exit(main())
