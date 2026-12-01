#!/usr/bin/env python3
"""Scaffold a new Lego module from templates/, then prove it conforms.

Usage:
    python3 tools/lego_new.py <dest-dir> --id vendor.module --title "My Module"
    python3 tools/lego_new.py <dest-dir> --id vendor.module --title "My Module" --lang node
    python3 tools/lego_new.py <dest-dir> --id vendor.module --title "My Module" --no-check

A generated module is correct by construction: the script refuses to write over an
existing directory, and (unless --no-check) runs the conformance validator on the
result and fails loudly if the template ever drifts from the contract.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*(\.[a-z0-9][a-z0-9_-]*)+$")


def render(text: str, values: dict[str, str]) -> str:
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    leftover = re.findall(r"\{\{[A-Z_]+\}\}", text)
    if leftover:
        raise SystemExit(f"lego_new: unsubstituted placeholders {leftover}")
    return text


def main() -> int:
    ap = argparse.ArgumentParser(description="Create a new Lego module.")
    ap.add_argument("dest", help="directory to create")
    ap.add_argument("--id", required=True, help="module id, e.g. vendor.module")
    ap.add_argument("--title", required=True, help="human-readable name")
    ap.add_argument("--description", default="", help="one or two sentences")
    ap.add_argument("--lang", choices=("nest", "node", "python"), default="nest",
                    help="nest = NestJS (default), node = plain Node, python")
    ap.add_argument("--no-check", action="store_true",
                    help="skip the conformance run after scaffolding")
    ap.add_argument("--build", action="store_true",
                    help="run the module's declared build (npm install && build) "
                         "before checking; required for --lang nest")
    args = ap.parse_args()

    if not ID_RE.match(args.id):
        print(f"lego_new: id {args.id!r} must look like 'vendor.module' "
              f"(lowercase, dotted)", file=sys.stderr)
        return 2

    dest = os.path.abspath(args.dest)
    if os.path.exists(dest):
        print(f"lego_new: {dest} already exists — refusing to overwrite", file=sys.stderr)
        return 2

    template = os.path.join(ROOT, "templates", args.lang)
    if not os.path.isdir(template):
        print(f"lego_new: template {template} missing", file=sys.stderr)
        return 2

    values = {
        "ID": args.id,
        "TITLE": args.title,
        "DESCRIPTION": args.description or args.title,
        # npm package names are lowercase and dash-separated, not dotted.
        "NPM_NAME": args.id.replace(".", "-").lower(),
    }

    for dirpath, _, filenames in os.walk(template):
        rel = os.path.relpath(dirpath, template)
        target_dir = dest if rel == "." else os.path.join(dest, rel)
        os.makedirs(target_dir, exist_ok=True)
        for name in filenames:
            src = os.path.join(dirpath, name)
            with open(src, "r", encoding="utf-8") as f:
                content = render(f.read(), values)
            with open(os.path.join(target_dir, name), "w", encoding="utf-8") as f:
                f.write(content)

    main_file = {"python": "src/main.py", "node": "src/main.js", "nest": "src/main.ts"}[args.lang]
    os.chmod(os.path.join(dest, main_file), 0o755)

    # Generate the typed surface from the schemas that were just copied. Doing it
    # here (rather than trusting the template's copy) means a module is typed even
    # if the template is edited and only partly regenerated.
    types_lang = {"nest": "ts", "node": "js", "python": "python"}[args.lang]
    types_tool = os.path.join(ROOT, "tools", "lego_types.py")
    proc = subprocess.run([sys.executable, types_tool, dest, "--lang", types_lang],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stderr[-1500:], file=sys.stderr)
        print("lego_new: could not generate src/wire.*; the module is untyped",
              file=sys.stderr)
        return 1

    print(f"lego_new: created {args.id} at {dest} ({args.lang})")

    # A compiled module cannot be checked until it is built. Say so plainly
    # rather than reporting a conformance failure the user cannot act on.
    build = {}
    manifest_path = os.path.join(dest, "lego.json")
    try:
        with open(manifest_path, "r", encoding="utf-8") as f:
            build = json.load(f).get("build") or {}
    except (OSError, json.JSONDecodeError):
        pass

    if build and not args.build:
        steps = " && ".join(
            " ".join(step) for step in [build["command"]] + (
                [build["then"]] if build.get("then") else [])
        )
        print(f"lego_new: this module is compiled. Before it can run:")
        print(f"    cd {dest} && {steps}")
        print(f"  then: python3 {os.path.join(ROOT, 'tools', 'lego_conform.py')} {dest}")
        print(f"  or re-run with --build to do it now.")
        return 0

    if build and args.build:
        for step in [build["command"]] + ([build["then"]] if build.get("then") else []):
            print(f"lego_new: running {(' '.join(step))}")
            proc = subprocess.run(step, cwd=dest, capture_output=True, text=True)
            if proc.returncode != 0:
                print(proc.stdout[-2000:], file=sys.stderr)
                print(proc.stderr[-2000:], file=sys.stderr)
                print(f"lego_new: build failed at {(' '.join(step))}", file=sys.stderr)
                return 1

    if not args.no_check:
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "lego_conform.py"), dest,
             "--skip-determinism"],
            capture_output=True, text=True,
        )
        if proc.returncode != 0:
            print(proc.stdout[-3000:], file=sys.stderr)
            print("lego_new: the generated module FAILED conformance — "
                  "the template is broken, not your new module", file=sys.stderr)
            return 1
        print("lego_new: conformance verified")

    return 0


if __name__ == "__main__":
    sys.exit(main())
