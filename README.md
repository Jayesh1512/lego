# Lego

A contract for building software out of interchangeable modules, in any language.

A module is a program that reads JSON on stdin and writes JSON on stdout. An app
runs modules; it never imports them. That is the whole idea, and everything here
exists to keep it true.

```
app  ──JSON on stdin──▶  module process  ──JSON on stdout──▶  app
                              (any language)
```

## Why this shape

- **Language is not a constraint.** A Python module, a Node module, and a Go module
  are equally valid. Nothing is shared but bytes.
- **The contract is enforced, not documented.** `tools/lego_conform.py` runs a
  module and proves it obeys the contract before any app trusts it.
- **No daemon, no framework, no dependencies.** Modules are spawned per call.
  There is nothing to install to write one.

## Files

| Path | What it is |
|---|---|
| `spec/CONTRACT.md` | The wire protocol. Read this first. |
| `spec/MANIFEST.md` | The `lego.json` manifest every module ships. |
| `tools/lego_conform.py` | Conformance validator. Stdlib only. |
| `tools/lego_new.py` | Scaffold a new module from a template. |
| `templates/python/`, `templates/node/` | Starting points, correct by construction. |
| `examples/` | Two working modules, in two languages. |
| `tests/` | Self-verifying suite, including deliberately broken fixtures. |

## Quick start

Write a module:

```bash
python3 tools/lego_new.py ~/code/my-module \
  --id acme.report --title "Report Builder" \
  --description "Builds a report from facts."

# node instead of python:
python3 tools/lego_new.py ~/code/my-module --id acme.report \
  --title "Report Builder" --lang node
```

The scaffolder runs the validator on what it just wrote, so you start from green.

Check any module against the contract:

```bash
python3 tools/lego_conform.py examples/echo-module
python3 tools/lego_conform.py examples/uppercase-module --json
```

Run the framework's own tests:

```bash
python3 tests/test_conformance.py
```

## A module, in full

`lego.json`:

```json
{
  "manifestVersion": "1",
  "id": "acme.uppercase",
  "version": "1.0.0",
  "contract": "1.0",
  "title": "Uppercase",
  "kind": "extractor",
  "command": ["python3", "src/main.py"],
  "ops": {
    "run": {
      "inputSchema": "./schemas/run.input.json",
      "outputSchema": "./schemas/run.output.json",
      "exampleInput": { "text": "hello" }
    }
  },
  "kindConsumes": ["text"],
  "kindProduces": ["text_uppercase"],
  "effects": { "reads": [], "writes": [], "destructive": false }
}
```

`src/main.py` (abridged — the template handles the error paths):

```python
import json, sys
req = json.load(sys.stdin)
print(json.dumps({
    "contract": "1.0",
    "callId": req["callId"],
    "status": "ok",
    "output": {"text": req["input"]["text"].upper()},
}))
```

That is genuinely it. See `spec/CONTRACT.md` §10 for the honest minimum.

## What the validator proves

`lego_conform.py` runs ~40 checks in two groups.

Static (manifest only):
- required fields present; `id` is a dotted namespace; `version` is semver
- `contract` major matches; `kind` is a known label
- `command` is an argv array — never a shell string — and the executable resolves
- `ops.run` exists; every referenced schema file exists and parses
- wiring tokens are well-formed; `effects` is declared completely

Runtime (it actually spawns the module):
- honours exit-code semantics, and never conflates a reported error with a crash
- echoes `callId`, matches `contract`, returns only `ok`/`error`
- `output` validates against the module's own `outputSchema`
- tolerates unknown envelope fields, so the contract can grow
- is deterministic — or declared `nondeterministic: true`
- writes no log noise to stdout

A module that passes is not necessarily *correct*, only *composable*. Correctness
is the module's own business.

## Design decisions worth knowing

**Per-call, not a daemon.** Modules are spawned per invocation. A killed call
leaves nothing behind, and there is no connection lifecycle to manage. Long work is
modelled as multiple calls with explicit state, never a background process.

**`command` is an argv array, never a shell string.** No `sh -c`, no globs, no
pipes. This deletes an entire class of injection bugs and makes a module runnable
on any OS identically.

**Errors are data; crashes are bugs.** Exit `0` with `status: "ok"`, or exit `1`
with `status: "error"` and a structured code. Anything else is a crash and the app
must treat it as a defect in the module, not as information. The validator tests
that a module does not confuse the two.

**`effects` is enforced, not documentation.** A module declares what it reads and
writes. An app may refuse to run a module whose declared writes exceed its
permissions. A module writing outside its declaration is broken.

**`nondeterministic: true` costs money to get wrong.** Apps disable replay and
caching for those modules. The validator runs your module twice and fails it if the
answers disagree when you claimed determinism.

## Wiring

Modules declare the data kinds they `kindConsumes` and `kindProduces` — tokens like
`company`, `contact`, `dossier`, `score`, `draft`. An app wires a producer's token
to a consumer's token.

The token vocabulary is **not** defined here. Each app defines its own in its own
repo. This framework only requires that tokens be lowercase `snake_case` with no
version suffix; version lives in the schema.

Wiring is where the Lego metaphor earns its keep, and it is deliberately not built
yet — see below.

## Status

Built and verified:

- contract + manifest spec
- conformance validator (stdlib only, ~40 checks)
- Python and Node templates
- scaffolder that verifies its own output
- 18-test suite with negative fixtures

Deliberately not built yet:

- **the composer** — scanning modules, resolving token wiring, running a graph
- **the app runtime** — retries, deadlines, effect enforcement, run records
- **a registry** — publishing and discovering modules

The contract had to be real before any of those could be written against it. It is
now real, and it is proven: two languages, two working modules, four fixtures that
fail for the right reasons.

## Requirements

Python 3.9+ for the tools. Node 18+ only if you write Node modules. No third-party
packages anywhere.

---

Not affiliated with, endorsed by, or connected to the LEGO Group. "Lego" here is
used in its plain-English sense of interlocking parts, and the project is
unrelated to the toy company.
