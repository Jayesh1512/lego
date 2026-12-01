#!/usr/bin/env python3
"""
lego-conform — prove a module satisfies the Lego module contract.

Usage:
    python3 tools/lego_conform.py <path-to-module-dir-or-lego.json>
    python3 tools/lego_conform.py <path> --json
    python3 tools/lego_conform.py <path> --skip-determinism
    python3 tools/lego_conform.py <path> --examples

Exit codes:
    0  module conforms
    1  module violates the contract (see report)
    2  could not run the check at all (bad path, missing python feature)

Stdlib only, deliberately. A validator you cannot run is not a validator.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

CONTRACT_MAJOR = "1"
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*(\.[a-z0-9][a-z0-9_-]*)+$")
TOKEN_RE = re.compile(r"^[a-z][a-z0-9_]*$")
ERROR_CODE_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")

KINDS = {
    "source", "extractor", "resolver", "researcher", "people", "criterion",
    "aggregator", "finder", "writer", "checker", "exporter", "shell", "other",
}


# --------------------------------------------------------------------------
# Reporting
# --------------------------------------------------------------------------

class Report:
    def __init__(self) -> None:
        self.checks: list[dict] = []

    def add(self, name: str, ok: bool, detail: str = "", warn: bool = False) -> None:
        self.checks.append({
            "check": name,
            "ok": ok,
            "warn": warn and not ok,
            "detail": detail,
        })

    @property
    def failures(self) -> list[dict]:
        return [c for c in self.checks if not c["ok"] and not c["warn"]]

    @property
    def warnings(self) -> list[dict]:
        return [c for c in self.checks if c["warn"]]

    def render(self, module_id: str) -> str:
        lines = []
        for c in self.checks:
            mark = "PASS" if c["ok"] else ("WARN" if c["warn"] else "FAIL")
            line = f"  [{mark}] {c['check']}"
            if c["detail"] and not c["ok"]:
                line += f"\n         {c['detail']}"
            lines.append(line)
        total = len(self.checks)
        passed = sum(1 for c in self.checks if c["ok"])
        nf, nw = len(self.failures), len(self.warnings)
        lines.append("")
        lines.append(f"  {module_id}: {passed}/{total} checks passed"
                     f"  ({nf} failed, {nw} warned)")
        lines.append("  RESULT: " + ("CONFORMS" if nf == 0 else "DOES NOT CONFORM"))
        return "\n".join(lines)


# --------------------------------------------------------------------------
# Minimal JSON Schema validator (subset, stdlib-only)
# --------------------------------------------------------------------------

_JSON_TYPES = {
    "object": dict, "array": list, "string": str,
    "number": (int, float), "integer": int, "boolean": bool, "null": type(None),
}


def validate_schema(instance, schema, path="$") -> list[str]:
    """Validate against a conservative JSON Schema subset.

    Supports: type, required, properties, additionalProperties, items,
    enum, const, minimum, maximum, minLength, maxLength, anyOf, oneOf, allOf.

    This is intentionally a subset. If a module's schema uses a keyword outside
    it, the validator ignores that keyword rather than rejecting the instance —
    ignoring is a false pass, so the report flags unsupported keywords.
    """
    errors: list[str] = []

    if schema is True or schema == {}:
        return errors
    if schema is False:
        return [f"{path}: schema is false, nothing is valid"]
    if not isinstance(schema, dict):
        return errors

    for kw in ("allOf", "anyOf", "oneOf"):
        if kw in schema:
            subs = schema[kw]
            if kw == "allOf":
                for sub in subs:
                    errors.extend(validate_schema(instance, sub, path))
            else:
                outcomes = [validate_schema(instance, sub, path) for sub in subs]
                ok_count = sum(1 for o in outcomes if not o)
                if kw == "anyOf" and ok_count == 0:
                    errors.append(f"{path}: matches no anyOf branch")
                if kw == "oneOf" and ok_count != 1:
                    errors.append(f"{path}: matches {ok_count} oneOf branches, need exactly 1")

    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: expected const {schema['const']!r}, got {instance!r}")

    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: {instance!r} not in enum {schema['enum']!r}")

    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        ok = False
        for t in types:
            py = _JSON_TYPES.get(t)
            if py is None:
                continue
            if t == "integer" and isinstance(instance, bool):
                continue
            if t == "number" and isinstance(instance, bool):
                continue
            if isinstance(instance, py):
                ok = True
                break
        if not ok:
            errors.append(f"{path}: expected type {types}, got {type(instance).__name__}")

    if isinstance(instance, dict):
        for req in schema.get("required", []):
            if req not in instance:
                errors.append(f"{path}: missing required property {req!r}")
        props = schema.get("properties", {})
        for key, sub in props.items():
            if key in instance:
                errors.extend(validate_schema(instance[key], sub, f"{path}.{key}"))
        addl = schema.get("additionalProperties")
        if addl is False:
            extra = set(instance) - set(props)
            if extra:
                errors.append(f"{path}: unexpected properties {sorted(extra)}")
        elif isinstance(addl, dict):
            for key in set(instance) - set(props):
                errors.extend(validate_schema(instance[key], addl, f"{path}.{key}"))

    if isinstance(instance, list):
        items = schema.get("items")
        if isinstance(items, dict):
            for i, item in enumerate(instance):
                errors.extend(validate_schema(item, items, f"{path}[{i}]"))

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append(f"{path}: shorter than minLength {schema['minLength']}")
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            errors.append(f"{path}: longer than maxLength {schema['maxLength']}")

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{path}: below minimum {schema['minimum']}")
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append(f"{path}: above maximum {schema['maximum']}")

    return errors


def unsupported_keywords(schema, found: set | None = None) -> set:
    """Collect schema keywords this validator does not enforce."""
    found = found if found is not None else set()
    supported = {
        "type", "required", "properties", "additionalProperties", "items",
        "enum", "const", "minimum", "maximum", "minLength", "maxLength",
        "anyOf", "oneOf", "allOf", "description", "title", "default",
        "$schema", "$id", "examples", "format",
    }
    # Containers whose keys are user data (property names, def names), not keywords.
    containers = {"properties", "patternProperties", "definitions", "$defs",
                  "dependentSchemas"}
    if not isinstance(schema, dict):
        return found

    for key, value in schema.items():
        if key in containers:
            if isinstance(value, dict):
                for subschema in value.values():
                    unsupported_keywords(subschema, found)
            continue
        if key not in supported:
            found.add(key)
        if isinstance(value, dict):
            unsupported_keywords(value, found)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    unsupported_keywords(item, found)
    return found


# --------------------------------------------------------------------------
# Module invocation
# --------------------------------------------------------------------------

# spec/CONVENTIONS.md section 6. An exact version, optionally with a prerelease
# or build suffix. A caret, tilde, range, wildcard, tag, URL or file/git spec is not.
EXACT_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$")
LOCKFILE_NAMES = ("package-lock.json", "npm-shrinkwrap.json")
REQUIRED_NPMRC = ("save-exact=true", "package-lock=true", "engine-strict=true")


def is_exact_version(spec) -> bool:
    return isinstance(spec, str) and bool(EXACT_VERSION_RE.match(spec.strip()))


def read_npmrc(module_dir: str) -> dict:
    """Parse .npmrc into a dict of effective settings, ignoring comments."""
    settings: dict = {}
    path = os.path.join(module_dir, ".npmrc")
    if not os.path.isfile(path):
        return settings
    try:
        with open(path, "r", encoding="utf-8") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#") or line.startswith(";"):
                    continue
                if "=" in line:
                    key, value = line.split("=", 1)
                    settings[key.strip().lower()] = value.strip().lower()
    except OSError:
        pass
    return settings


def synthesize(schema) -> object:
    """Derive a minimal instance that should satisfy `schema`.

    The validator must not invent an arbitrary placeholder: a module with a strict
    input schema (`additionalProperties: false`, required fields) would be judged
    against input it never promised to accept. Building the smallest instance the
    schema allows is the honest test subject.
    """
    if not isinstance(schema, dict):
        return {}
    if "const" in schema:
        return schema["const"]
    if isinstance(schema.get("enum"), list) and schema["enum"]:
        return schema["enum"][0]
    for kw in ("allOf", "anyOf", "oneOf"):
        if isinstance(schema.get(kw), list) and schema[kw]:
            return synthesize(schema[kw][0])

    t = schema.get("type")
    if isinstance(t, list) and t:
        t = t[0]

    if t == "object" or (t is None and "properties" in schema):
        obj: dict = {}
        props = schema.get("properties", {})
        for name in schema.get("required", []):
            obj[name] = synthesize(props.get(name, {}))
        return obj
    if t == "array":
        return []
    if t == "string":
        return ""
    if t == "integer":
        minimum = schema.get("minimum", 0)
        return int(minimum) if isinstance(minimum, (int, float)) else 0
    if t == "number":
        minimum = schema.get("minimum", 0)
        return minimum if isinstance(minimum, (int, float)) else 0
    if t == "boolean":
        return False
    if t == "null":
        return None
    return {}


def load_manifest(module_dir: str) -> tuple[dict | None, str]:
    path = os.path.join(module_dir, "lego.json")
    if not os.path.isfile(path):
        return None, f"no lego.json in {module_dir}"
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f), ""
    except json.JSONDecodeError as e:
        return None, f"lego.json is not valid JSON: {e}"


def invoke(manifest: dict, module_dir: str, op: str, payload: dict,
           call_id: str = "conform-0001", deadline_ms: int = 60000,
           extra_envelope: dict | None = None,
           pad_to_bytes: int = 0) -> dict:
    """Spawn the module per the contract and return a structured result."""
    cmd = list(manifest["command"])
    exe = cmd[0]
    if "/" in exe:
        exe = os.path.join(module_dir, exe)
    cmd[0] = exe

    cwd = manifest.get("cwd")
    run_cwd = os.path.join(module_dir, cwd) if cwd else module_dir

    envelope = {
        "contract": manifest.get("contract", "1.0"),
        "callId": call_id,
        "moduleId": manifest["id"],
        "op": op,
        "input": payload,
        "context": {"cwd": os.path.abspath(run_cwd), "deadlineMs": deadline_ms},
    }
    if extra_envelope:
        envelope.update(extra_envelope)
    body = json.dumps(envelope)

    # JSON permits whitespace between any two tokens, so padding INSIDE the
    # object is schema-neutral while pushing the closing brace past the OS pipe
    # buffer (64 KiB). Padding after the JSON would not work: the whole object
    # would still land in the first chunk and a naive reader would succeed.
    if pad_to_bytes and len(body) < pad_to_bytes:
        filler = pad_to_bytes - len(body)
        body = "{" + (" " * filler) + body[1:]
    stdin_bytes = body.encode("utf-8")

    started = time.time()
    try:
        proc = subprocess.run(
            cmd,
            input=stdin_bytes,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=run_cwd,
            timeout=deadline_ms / 1000.0,
            env={"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", ""),
                 "LANG": "en_US.UTF-8"},
        )
    except subprocess.TimeoutExpired:
        return {"kind": "timeout", "durationMs": int((time.time() - started) * 1000),
                "stderr": "", "parsed": None, "exitCode": None}
    except FileNotFoundError as e:
        return {"kind": "spawn_failure", "durationMs": 0, "stderr": str(e),
                "parsed": None, "exitCode": None}

    duration = int((time.time() - started) * 1000)
    stderr = proc.stderr.decode("utf-8", "replace")
    stdout = proc.stdout.decode("utf-8", "replace")

    parsed, parse_error = None, None
    if stdout.strip():
        try:
            parsed = json.loads(stdout)
            if not isinstance(parsed, dict):
                parse_error = f"stdout JSON is {type(parsed).__name__}, expected object"
                parsed = None
        except json.JSONDecodeError as e:
            parse_error = f"stdout is not valid JSON: {e}"

    return {
        "kind": "ran",
        "exitCode": proc.returncode,
        "durationMs": duration,
        "stderr": stderr,
        "stdout": stdout,
        "parsed": parsed,
        "parseError": parse_error,
    }


def check_envelope(resp: dict, manifest: dict, call_id: str) -> tuple[list[str], dict | None]:
    """Validate the response envelope shape per CONTRACT.md §3."""
    problems: list[str] = []
    if resp.get("contract") != manifest.get("contract"):
        problems.append(
            f"response.contract {resp.get('contract')!r} != manifest.contract {manifest.get('contract')!r}")
    if resp.get("callId") != call_id:
        problems.append(f"callId not echoed (got {resp.get('callId')!r}, want {call_id!r})")
    status = resp.get("status")
    if status not in ("ok", "error"):
        problems.append(f"status must be 'ok' or 'error', got {status!r}")

    output = None
    if status == "ok":
        if "output" not in resp:
            problems.append("status is 'ok' but no output field")
        else:
            output = resp["output"]
    if status == "error":
        err = resp.get("error")
        if not isinstance(err, dict):
            problems.append("status is 'error' but error is missing or not an object")
        else:
            if not isinstance(err.get("code"), str) or not ERROR_CODE_RE.match(str(err.get("code"))):
                problems.append(f"error.code must be SCREAMING_SNAKE_CASE, got {err.get('code')!r}")
            if not isinstance(err.get("message"), str) or not err.get("message"):
                problems.append("error.message must be a non-empty string")
            if not isinstance(err.get("retryable"), bool):
                problems.append("error.retryable must be a boolean")
    return problems, output


# --------------------------------------------------------------------------
# Conformance run
# --------------------------------------------------------------------------

def conform(module_dir: str, skip_determinism: bool, use_examples: bool) -> Report:
    rep = Report()
    module_dir = os.path.abspath(module_dir)

    # --- manifest presence and parse
    manifest, err = load_manifest(module_dir)
    rep.add("manifest: parses as JSON", manifest is not None, err)
    if manifest is None:
        return rep
    mid = manifest.get("id", "<no id>")

    # --- manifest required fields
    for field in ("manifestVersion", "id", "version", "contract", "title", "command", "ops"):
        rep.add(f"manifest: has required field {field!r}", field in manifest,
                f"missing {field!r}")

    rep.add("manifest: manifestVersion is '1'",
            manifest.get("manifestVersion") == "1",
            f"got {manifest.get('manifestVersion')!r}")

    rep.add("manifest: id matches dotted namespace",
            bool(isinstance(manifest.get("id"), str) and ID_RE.match(manifest["id"])),
            f"got {manifest.get('id')!r}; must look like 'vendor.module'")

    rep.add("manifest: version is semver",
            bool(isinstance(manifest.get("version"), str) and SEMVER_RE.match(manifest["version"])),
            f"got {manifest.get('version')!r}")

    contract = manifest.get("contract", "")
    contract_major = str(contract).split(".")[0] if contract else ""
    rep.add(f"manifest: contract major is {CONTRACT_MAJOR}",
            contract_major == CONTRACT_MAJOR, f"got {contract!r}")

    kind = manifest.get("kind")
    rep.add("manifest: kind is a known label", kind in KINDS,
            f"got {kind!r}; expected one of {sorted(KINDS)}")

    # --- command
    cmd = manifest.get("command")
    cmd_ok = isinstance(cmd, list) and len(cmd) > 0 and all(isinstance(c, str) for c in cmd)
    rep.add("manifest: command is a non-empty argv array", cmd_ok, f"got {cmd!r}")
    if cmd_ok:
        shell_meta = [c for c in cmd if any(m in c for m in ("&&", "||", "|", ";", "$(", "`", ">", "<"))]
        rep.add("manifest: command has no shell metacharacters", not shell_meta,
                f"suspicious elements {shell_meta}; use argv, not a shell string")
        first = cmd[0]
        if "/" in first:
            resolved = os.path.join(module_dir, first)
            rep.add("manifest: command executable exists",
                    os.path.exists(resolved), f"{resolved} not found")
        else:
            rep.add("manifest: command executable on PATH",
                    shutil.which(first) is not None, f"{first!r} not found on PATH")

    # --- ops
    ops = manifest.get("ops") or {}
    rep.add("manifest: ops contains 'run'", "run" in ops, "every module must support op 'run'")

    bad_ops = [name for name in ops if not isinstance(name, str) or not TOKEN_RE.match(name)]
    rep.add("manifest: op names are lowercase snake_case", not bad_ops,
            f"bad op names: {bad_ops}; ops are the module's public surface — an app "
            f"calls them by name, so they are lowercase snake_case and permanent")

    schema_cache: dict[str, dict] = {}
    all_keywords: set = set()
    for op_name, spec in ops.items():
        for key in ("inputSchema", "outputSchema"):
            rel = spec.get(key)
            label = f"manifest: op {op_name!r} {key} exists"
            if not rel:
                rep.add(label, False, f"missing {key}")
                continue
            path = os.path.join(module_dir, rel)
            if not os.path.isfile(path):
                rep.add(label, False, f"{path} not found")
                continue
            try:
                with open(path, "r", encoding="utf-8") as f:
                    schema = json.load(f)
                schema_cache[f"{op_name}.{key}"] = schema
                all_keywords |= unsupported_keywords(schema)
                rep.add(label, True)
                rep.add(f"manifest: op {op_name!r} {key} is a JSON Schema object",
                        isinstance(schema, dict), f"got {type(schema).__name__}")
            except json.JSONDecodeError as e:
                rep.add(label, False, f"{path} is not valid JSON: {e}")

    if all_keywords:
        rep.add("schemas: only validator-supported keywords used", False,
                f"unvalidated keywords present: {sorted(all_keywords)} — "
                f"these are ignored, not checked", warn=True)
    else:
        rep.add("schemas: only validator-supported keywords used", True)

    # --- wiring tokens
    produces = manifest.get("kindProduces", [])
    consumes = manifest.get("kindConsumes", [])
    rep.add("manifest: kindProduces is a token list",
            isinstance(produces, list) and all(isinstance(t, str) for t in produces),
            f"got {produces!r}")
    rep.add("manifest: kindConsumes is a token list",
            isinstance(consumes, list) and all(isinstance(t, str) for t in consumes),
            f"got {consumes!r}")
    bad_tokens = [t for t in list(produces) + list(consumes)
                  if not isinstance(t, str) or not TOKEN_RE.match(t)]
    rep.add("manifest: all wiring tokens match ^[a-z][a-z0-9_]*$", not bad_tokens,
            f"bad tokens: {bad_tokens}")
    overlap = set(produces) & set(consumes) if isinstance(produces, list) and isinstance(consumes, list) else set()
    rep.add("manifest: no token is both consumed and produced", not overlap,
            f"overlapping tokens {sorted(overlap)} — legal but check for a cycle", warn=True)

    # --- effects
    effects_raw = manifest.get("effects")
    effects: dict = effects_raw if isinstance(effects_raw, dict) else {}
    effects_ok = all(k in effects for k in ("reads", "writes", "destructive"))
    rep.add("manifest: effects declares reads, writes, destructive", effects_ok,
            f"got {effects_raw!r}")
    if effects_ok:
        rep.add("manifest: effects.reads and .writes are arrays",
                isinstance(effects["reads"], list) and isinstance(effects["writes"], list),
                f"reads={effects['reads']!r} writes={effects['writes']!r}")
        rep.add("manifest: destructive is a boolean",
                isinstance(effects["destructive"], bool), f"got {effects['destructive']!r}")

    # --- file layout (spec/CONVENTIONS.md section 1.2) ---------------------
    layout_problems = []
    for op_name, spec in ops.items():
        for direction, key in (("input", "inputSchema"), ("output", "outputSchema")):
            rel = spec.get(key)
            if not isinstance(rel, str):
                continue
            base = os.path.basename(rel)
            expected = f"{op_name}.{direction}.json"
            if base != expected:
                layout_problems.append(
                    f"op {op_name!r} {key} is {base!r}, expected {expected!r}")
    rep.add("layout: schema filenames follow <op>.<direction>.json",
            not layout_problems, "; ".join(layout_problems))

    # --- generated types (spec/CONVENTIONS.md section 9) -------------------
    # If a module ships a generated typed surface, it must match its schemas. A
    # stale wire file is worse than none: it types fields that no longer exist.
    wire_lang = None
    for lang, name in (("python", "wire.py"), ("ts", "wire.ts"), ("js", "wire.js")):
        if os.path.isfile(os.path.join(module_dir, "src", name)):
            wire_lang = lang
            break
    if wire_lang:
        types_tool = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lego_types.py")
        try:
            proc = subprocess.run(
                [sys.executable, types_tool, module_dir, "--lang", wire_lang, "--check"],
                capture_output=True, text=True, timeout=60)
            rep.add("types: generated types match the schemas", proc.returncode == 0,
                    (proc.stderr or proc.stdout).strip()[:400])
        except (OSError, subprocess.SubprocessError) as e:
            rep.add("types: generated types match the schemas", False,
                    f"could not run lego_types.py: {e}")

    # --- package management (spec/CONVENTIONS.md section 5) ----------------
    # Only applies to modules that ship a package.json. A Python module has none,
    # and must not be failed for it.
    pkg_path = os.path.join(module_dir, "package.json")
    pkg: dict | None = None
    if os.path.isfile(pkg_path):
        try:
            with open(pkg_path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            pkg = loaded if isinstance(loaded, dict) else None
            rep.add("package: package.json parses", pkg is not None,
                    f"expected a JSON object, got {type(loaded).__name__}")
        except json.JSONDecodeError as e:
            rep.add("package: package.json parses", False, f"not valid JSON: {e}")

    if pkg is not None:
        floaters = []
        for field in ("dependencies", "devDependencies",
                      "optionalDependencies", "peerDependencies"):
            for dep_name, dep_spec in (pkg.get(field) or {}).items():
                if not is_exact_version(dep_spec):
                    floaters.append(f"{dep_name}={dep_spec!r}")
        rep.add("package: every dependency is pinned exactly", not floaters,
                ("not an exact version: " + ", ".join(sorted(floaters)[:8]) +
                 " — spec/CONVENTIONS.md section 5 forbids ranges, wildcards, "
                 "tags and URLs") if floaters else "")

        has_lock = [n for n in LOCKFILE_NAMES
                    if os.path.isfile(os.path.join(module_dir, n))]
        rep.add("package: lockfile is present", bool(has_lock),
                f"none of {list(LOCKFILE_NAMES)} found; exact versions in "
                f"package.json are not reproducible without a lockfile")

        npmrc = read_npmrc(module_dir)
        missing_npmrc = [s for s in REQUIRED_NPMRC
                         if npmrc.get(s.split("=")[0]) != s.split("=")[1]]
        rep.add("package: .npmrc sets save-exact=true", not missing_npmrc,
                ("missing or wrong: " + ", ".join(missing_npmrc) +
                 " — without these a future install reintroduces a range")
                if missing_npmrc else "")

    build_spec = manifest.get("build")
    if isinstance(build_spec, dict):
        build_cmd = build_spec.get("command") or []
        joined = " ".join(build_cmd) if isinstance(build_cmd, list) else str(build_cmd)
        uses_install = "install" in joined and "ci" not in joined
        rep.add("package: build uses npm ci, not npm install", not uses_install,
                f"build.command is {joined!r}; npm install rewrites the lockfile, "
                f"npm ci refuses to run when it disagrees with package.json")
        produces = build_spec.get("produces")
        if isinstance(produces, str) and produces:
            effects_writes = effects.get("writes") or []
            glob = f"fs:{produces.rstrip('/')}/**"
            rep.add("package: build output is declared in effects.writes",
                    any(w == glob or w.startswith(f"fs:{produces.rstrip('/')}")
                        for w in effects_writes
                        if isinstance(w, str)),
                    f"build produces {produces!r} but effects.writes is "
                    f"{effects_writes!r}; expected {glob!r}")

    # --- executable behaviour
    if not cmd_ok or "run" not in ops:
        rep.add("runtime: module invoked", False, "skipped — command or ops invalid")
        return rep

    run_spec = ops["run"]
    in_schema = schema_cache.get("run.inputSchema", {})
    out_schema = schema_cache.get("run.outputSchema", {})

    sample = run_spec.get("exampleInput")
    if sample is None:
        sample = synthesize(in_schema)
        if use_examples:
            rep.add("runtime: manifest provides ops.run.exampleInput", False,
                    "no exampleInput declared; the validator synthesised one from "
                    "inputSchema, which may not exercise the module meaningfully",
                    warn=True)

    # CONTRACT.md §2: input is always an object, never null.
    if not isinstance(sample, dict):
        rep.add("runtime: input sample is a JSON object", False,
                f"got {type(sample).__name__}; CONTRACT.md §2 requires input to be an object")
        return rep
    rep.add("runtime: input sample is a JSON object", True)

    sample_errors = validate_schema(sample, in_schema)
    rep.add("runtime: input sample validates against inputSchema",
            not sample_errors, "; ".join(sample_errors))

    call_id = "conform-run-1"
    result = invoke(manifest, module_dir, "run", sample, call_id=call_id)
    rkind = result["kind"]

    if rkind == "timeout":
        rep.add("runtime: module responds before deadline", False,
                f"timed out after {result['durationMs']}ms")
        return rep
    if rkind == "spawn_failure":
        rep.add("runtime: module spawns", False, result["stderr"])
        return rep

    rep.add("runtime: module spawns", True)

    # --- crash, or handled error? -------------------------------------------
    # The presence of a valid envelope is the reliable discriminator, NOT the
    # exit code: every mainstream runtime (Node, Python, Go, Rust) exits 1 on an
    # uncaught exception, which is the same code the contract assigns to a
    # handled error. Testing the exit code first would report a crash as a
    # clean, handled failure. Test the envelope first.
    exit_code = result["exitCode"]
    parsed = result["parsed"]

    if parsed is None:
        stderr_tail = (result.get("stderr") or "").strip()
        detail = f"exit {exit_code}; stdout is not a JSON object"
        if stderr_tail:
            detail += f"; stderr: {stderr_tail[:400]}"
        else:
            detail += "; stderr empty"
        rep.add("runtime: module produced an envelope", False, detail)
        return rep

    rep.add("runtime: module produced an envelope", True)
    rep.add("runtime: stdout is one JSON object", True)

    problems, output = check_envelope(parsed, manifest, call_id)
    rep.add("runtime: response envelope is valid", not problems, "; ".join(problems))

    status = parsed.get("status")

    if status == "ok":
        rep.add("runtime: exit code agrees with status", exit_code == 0,
                f"status is 'ok' but exit code is {exit_code} — a success must exit 0")
        if "output" in parsed and out_schema:
            errs = validate_schema(parsed["output"], out_schema)
            rep.add("runtime: output validates against outputSchema", not errs,
                    "; ".join(errs[:6]))
    elif status == "error":
        rep.add("runtime: exit code agrees with status",
                exit_code != 0,
                "status is 'error' but exit code is 0 — a reported failure must "
                "exit non-zero, or an app will treat it as success")
        err = parsed.get("error") or {}
        rep.add("runtime: sample input was accepted", False,
                f"module reported {err.get('code')!r}: {err.get('message')!r}. The "
                f"sample came from ops.run.exampleInput, or was synthesised from "
                f"inputSchema if none was declared — declare a realistic "
                f"exampleInput if your schema cannot express valid input",
                warn=True)
        return rep
    else:
        rep.add("runtime: status is 'ok' or 'error'", False, f"got {status!r}")
        return rep

    def succeeded(res: dict) -> bool:
        p = res.get("parsed")
        return (res.get("exitCode") == 0 and isinstance(p, dict)
                and p.get("status") == "ok")

    # --- determinism: two identical calls. Compare status+output only —
    # the envelope also carries callId, which differs by design.
    if skip_determinism:
        rep.add("runtime: deterministic (two identical calls agree)", True, "skipped by flag")
    elif manifest.get("nondeterministic") is True:
        rep.add("runtime: deterministic (two identical calls agree)", True,
                "module declares nondeterministic")
    elif parsed is not None and parsed.get("status") == "ok":
        second = invoke(manifest, module_dir, "run", sample, call_id=call_id)
        second_parsed = second.get("parsed") or {}
        first_sig = (parsed.get("status"), parsed.get("output"))
        second_sig = (second_parsed.get("status"), second_parsed.get("output"))
        rep.add("runtime: deterministic (two identical calls agree)",
                first_sig == second_sig,
                "output differs between two identical calls but the manifest does not "
                "set nondeterministic:true — apps would wrongly cache this")
    else:
        rep.add("runtime: deterministic (two identical calls agree)", True,
                "not applicable — the sample call did not succeed")

    # --- unknown envelope field tolerance (CONTRACT.md §2)
    r_unknown = invoke(manifest, module_dir, "run", sample,
                       call_id="conform-run-unknown",
                       extra_envelope={"legoUnknownTopLevel": {"ignore": "me"}})
    rep.add("runtime: unknown envelope fields tolerated", succeeded(r_unknown),
            f"module returned exit {r_unknown.get('exitCode')} when the envelope "
            f"carried an unknown field; per CONTRACT.md §2 a module must ignore "
            f"unknown fields so the contract can grow")

    # --- large input: stdin arrives in chunks, not in one piece ------------
    # The OS pipe buffer is 64 KiB on macOS and Linux. A module that reads a
    # single chunk parses small payloads happily and truncates real ones.
    big = invoke(manifest, module_dir, "run", sample,
                 call_id="conform-run-big", pad_to_bytes=262144)
    if big.get("exitCode") is None:
        rep.add("runtime: survives input larger than the pipe buffer", False,
                f"module did not complete on a 256 KiB request ({big['kind']})")
    else:
        big_ok = succeeded(big)
        rep.add("runtime: survives input larger than the pipe buffer", big_ok,
                f"the body was valid JSON padded with whitespace inside the object "
                f"to 256 KiB, so it arrives in several OS pipe chunks; module exited "
                f"{big.get('exitCode')}. Read stdin to EOF — never assume one chunk")

    # --- stderr shape: log records must be JSON Lines (CONVENTIONS section 8) --
    # A warning, not a failure: runtimes emit their own non-JSON chatter (Python
    # warnings, Node deprecations) and that must not fail a conforming module.
    stderr_text = (result.get("stderr") or "").strip()
    if stderr_text:
        offenders = []
        for line in stderr_text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                offenders.append(line[:120])
                continue
            if not isinstance(record, dict) or "level" not in record or "msg" not in record:
                offenders.append(line[:120])
        rep.add("logging: stderr is structured JSON lines", not offenders,
                (f"{len(offenders)} line(s) are not JSON records with level and msg, "
                 f"e.g. {offenders[0]!r} — spec/CONVENTIONS.md section 8 requires one "
                 f"JSON object per line") if offenders else "", warn=True)
    else:
        rep.add("logging: stderr is structured JSON lines", True)

    # --- colour is presentation, not transport (CONVENTIONS 8.7) -----------
    rep.add("logging: stderr carries no ANSI escapes", "\x1b" not in stderr_text,
            "ANSI escapes found on stderr — colour belongs in the presenter "
            "(tools/lego_log.py), never in the record; spec/CONVENTIONS.md section 8.7",
            warn=True)

    # --- stdout purity
    if result.get("parseError"):
        rep.add("runtime: stdout carries no log noise", False, result["parseError"])
    elif result.get("stdout") and result["stdout"].strip() != json.dumps(parsed, separators=(",", ":")) \
            and result["stdout"].strip() != json.dumps(parsed):
        rep.add("runtime: stdout carries no log noise", True,
                "stdout has formatting beyond the envelope but parsed cleanly", warn=True)
    else:
        rep.add("runtime: stdout carries no log noise", True)

    return rep


def main() -> int:
    ap = argparse.ArgumentParser(description="Check a module against the Lego contract.")
    ap.add_argument("module", help="module directory or path to lego.json")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--skip-determinism", action="store_true")
    ap.add_argument("--examples", action="store_true",
                    help="use ops.run.exampleInput instead of a placeholder")
    args = ap.parse_args()

    target = args.module
    if os.path.isfile(target):
        target = os.path.dirname(os.path.abspath(target))
    if not os.path.isdir(target):
        print(f"lego-conform: no such directory: {target}", file=sys.stderr)
        return 2

    rep = conform(target, args.skip_determinism, args.examples)
    manifest, _ = load_manifest(target)
    mid = (manifest or {}).get("id", target)

    if args.json:
        print(json.dumps({
            "module": mid,
            "conforms": len(rep.failures) == 0,
            "checks": rep.checks,
            "failures": rep.failures,
            "warnings": rep.warnings,
        }, indent=2))
    else:
        print(f"\nlego-conform  module={mid}")
        print(f"  dir={target}\n")
        print(rep.render(mid))
        print()

    return 0 if len(rep.failures) == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
