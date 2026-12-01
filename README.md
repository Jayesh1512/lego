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
| `spec/CONVENTIONS.md` | Folders, filenames, test shape, versioning, and exact package pinning. Enforced, not advisory. |
| `tools/lego_conform.py` | Conformance validator. Stdlib only. |
| `tools/lego_new.py` | Scaffold a new module from a template. |
| `tools/lego_log.py` | Render JSON Lines log records for a human, with colour. The only place colour exists. |
| `tools/lego_types.py` | Generate `src/wire.*` — static types plus a runtime validator — from the schemas. |
| `tools/lego_inspect.py` | List what a module — or a whole workspace — can do. The discovery tool. |
| `templates/nest/`, `templates/node/`, `templates/python/` | Starting points, correct by construction. `nest` is the default. |
| `examples/` | Three working modules: echo and textstats (Python), uppercase (Node). textstats shows the async + streaming stdin pattern. |
| `tests/` | Self-verifying suite, including deliberately broken fixtures. |
| `AGENTS.md` | **Read this before contributing** — contract invariants, engineering rules, and the working agreement two agents follow. |

## Quick start

Write a module. NestJS is the default for the Node family:

```bash
# NestJS (default). Compiled, so it needs --build once.
python3 tools/lego_new.py ~/code/my-module \
  --id acme.report --title "Report Builder" \
  --description "Builds a report from facts." --build

# plain Node: no build step, 3.5x cheaper per call
python3 tools/lego_new.py ~/code/my-module \
  --id acme.report --title "Report Builder" --lang node

# Python
python3 tools/lego_new.py ~/code/my-module \
  --id acme.report --title "Report Builder" --lang python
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
- survives a request larger than the OS pipe buffer, which catches readers that
  assume stdin arrives in one piece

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

## Writing a module in JavaScript

Nothing about the contract is Python-shaped: it is JSON over stdio, so Node is a
first-class citizen. `examples/uppercase-module` and `templates/node` are both
Node. But JS has four traps that Python does not, and all four are silent until
they bite:

**1. `process.exit()` truncates stdout.** On a pipe, `process.exit(0)` can cut the
response off mid-write. Measured: an envelope of 400 KB arrived as 131072 bytes —
exactly the pipe buffer. Set `process.exitCode` and let the event loop drain.

```js
process.stdout.write(JSON.stringify(envelope) + '\n');
process.exitCode = 0;        // correct
// process.exit(0);          // truncates under load
```

**2. `console.log` writes to stdout, which is your response channel.** One stray
`console.log` corrupts the envelope and the app sees a crash. Log with
`console.error`. The validator fails any module whose stdout is not pure JSON.

**3. An unhandled rejection exits `1`** — the same code the contract gives a
handled error. Without a `.catch()`, a thrown error looks like a clean, reported
failure. Always terminate with:

```js
main().catch((err) => {
  emit({ contract: '1.0', callId: '', status: 'error',
         error: { code: 'INTERNAL', message: String(err), retryable: false } }, 1);
});
```

**4. stdin is a stream.** The single most common Node module bug:

```js
// wrong: passes on small input, dies past 64 KiB
process.stdin.once('data', (chunk) => JSON.parse(chunk.toString()));

// right: accumulate to EOF
const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
const req = JSON.parse(Buffer.concat(chunks).toString('utf8'));
```

The validator sends a 256 KiB request to catch exactly this — the bug is invisible
to any small-payload test, which is why it is in the suite.

## NestJS is the default, and it is not free

`--lang nest` is the default for the Node family. A NestJS module bootstraps a real
DI container per call, so a service you write as a module can be promoted into a
long-lived Nest server without a rewrite. The container is the point.

The cost, measured on the same trivial work:

| Implementation | Per call | `node_modules` | Build step | Runs from a bare clone |
|---|---|---|---|---|
| NestJS standalone | **~130 ms** | 17 MB | `npm run build` | no |
| plain Node | 40 ms | none | none | yes |
| Bun | 15 ms | none | none | yes |
| Python | 30 ms | none | none | yes |

That fixed overhead only hurts in proportion to how much work the module does:

| The module's own work | NestJS overhead | Total |
|---|---|---|
| 10 ms (a transform) | +90 ms | **~10x slower** |
| 1 s (a network call) | +90 ms | 9% slower |
| 5 s (an LLM call) | +90 ms | 2% slower |

Heavy modules — LLM calls, crawls, enrichment — pay almost nothing. A 20-step graph
of trivial transforms goes from 0.8 s to 2.6 s of pure spawn overhead. Choose per
module, not out of habit: `--lang node` exists for the cheap, frequent ones.

Because a compiled module cannot run from a fresh clone, its manifest declares how
to build it (see `spec/MANIFEST.md` § Build):

```json
"build": { "command": ["npm", "install"], "then": ["npm", "run", "build"], "produces": "dist/" }
```

`lego_new.py --build` runs it for you, then verifies conformance. Details and the
full rationale: `templates/nest/README.md`.

## Runtimes are interchangeable

`command` is the only runtime-specific field in a manifest. Everything else — the
envelopes, the exit codes, the schemas — is identical. Verified:

| Runtime | Source | Result |
|---|---|---|
| `node` | `src/main.js` | conforms |
| `bun` | `src/main.js` — **the same file** | conforms |
| `node` | `src/main.ts` — TypeScript, no build step | conforms |
| `bun` | `src/main.ts` — **the same file** | conforms |
| `python3` | `src/main.py` | conforms |

Switching runtimes is a one-line manifest edit:

```json
"command": ["node", "src/main.js"]
"command": ["bun",  "src/main.js"]
"command": ["node", "src/main.ts"]
```

Per-runtime flags are legitimate, because `command` is an argv array:

```json
"command": ["deno", "run", "--quiet", "src/main.js"]
```

**What does differ is startup cost.** Measured on this machine, same trivial work,
median of 15 runs: `bun` 20 ms, `python3` 30 ms, `node` 40 ms. That is per call,
because invocation is per-call by design. A 20-module pipeline pays 0.4 s on Bun or
0.8 s on Node in pure spawn overhead. It does not change what plugs into what — it
changes your bill.

## What can this module do?

Its `ops`. That map in `lego.json` *is* the module's functionality — everything else
in the manifest is metadata around that surface. Do not read it by hand:

```bash
python3 tools/lego_inspect.py examples/textstats-module

acme.textstats  1.0.0  (contract 1.0)  kind=extractor
  Counts words, lines and characters in input.text.

  CAPABILITIES  (what this module can do)
    run   [idempotent] — Count words, lines and characters in input.text.
      takes   1 field, 1 required
        text  string  required
      gives   3 fields, 3 required
        chars  integer  required
        lines  integer  required
        words  integer  required

  WIRING
    consumes  text
    produces  text_stats

  EFFECTS
    reads        -
    writes       -
    destructive  no

  RUNTIME
    command        node src/main.js
    timeout        10000 ms
    deterministic  yes
```

Across a whole tree — every module found under the path, as a table:

```bash
python3 tools/lego_inspect.py . --brief

MODULE          VERSION  KIND       OPS  CONSUMES  PRODUCES        EFFECTS
lego.echo       1.0.0    other      run  -         -               -
acme.textstats  1.0.0    extractor  run  text      text_stats      -
lego.uppercase  1.0.0    extractor  run  text      text_uppercase  -
```

`--capabilities` is the focused view: only what each module can do, no metadata.

```bash
python3 tools/lego_inspect.py examples --capabilities
```

Required fields are listed before optional ones and marked as such; nested shapes are
shown inline (`array<string>`, `object{name}`); schema file paths are omitted, because
they do not tell a reader what the module does.

`--json` gives the shape a composer consumes — id, ops, tokens produced and consumed,
effects — so it can decide what wires to what without loading any module's code.
`--check` additionally runs conformance, which is the only flag that executes a module.

Op names are lowercase `snake_case`, `run` is mandatory, and they are permanent: an app
calls an op by name, so renaming one breaks every caller and is a major version event.

## Conventions (enforced)

`spec/CONVENTIONS.md` is normative and — unusually for a conventions document — mostly
checked by machine. The short version:

**Every module has the same shape:**

```
<name>-module/
  lego.json            always this name, always at the root
  schemas/run.input.json      <op>.<direction>.json
  schemas/run.output.json
  src/main.<ext>       interpreted modules
  package.json / package-lock.json / .npmrc    Node and TS only
  dist/                generated, never committed
```

**Naming:** directories `lowercase-with-hyphens`; examples and fixtures end in
`-module`; templates are a bare language name (`nest`, `node`, `python`); Python files
`snake_case.py`; TypeScript follows Nest's `<name>.<role>.ts`; JSON Schema is
`<op>.<direction>.json`. No version numbers in filenames, no spaces, no uppercase
outside top-level docs.

**Tests, by what can go wrong:** tool code needs a passing case, a rejecting case, and
a regression named for the bug. A validator check needs a fixture that fails *only*
that check. A module needs conformance (from the validator, not hand-rolled) plus one
test that it computes the right answer — composability is not correctness. A template
is scaffolded and invoked. Docs are tested for accuracy, not prose.

**Structure is the same in every language — ports and adapters:**

```
src/main.<ext>      boundary: stdin/stdout, exit codes. No domain logic.
src/service.<ext>   the domain: one class, one method per op, collaborators injected
src/ports.<ext>     interfaces the domain needs (Protocol / abstract class / typedef)
src/adapters.<ext>  implementations; the only layer touching network, disk, clock
src/errors.<ext>    typed errors with stable codes
src/log.<ext>       structured logger, stderr only
```

`service` never touches stdin, stdout or the clock; `main` never contains a business
rule. That is what makes a module testable without spawning a process and liftable into
a server without a rewrite.

**Type safety comes from the schemas, in every language.** `tools/lego_types.py` reads
the op schemas and emits `src/wire.<ext>`: TypedDict / `interface` / JSDoc typedef for
the static side, and a `validate_input` / `validate_output` pair for the runtime side.
Both are generated, so they cannot drift, and the validator fails a module whose wire
file is stale. A caller sending the wrong shape gets `BAD_INPUT` with a list of JSON
pointer problems (`$.text: expected string, got number`) — not a `KeyError` or an
`undefined`. Off-schema *output* is `INTERNAL`, because that is a bug in the module
and a valid-looking envelope would hide it.

**Logging** is JSON Lines on stderr — `ts`, `level`, `msg`, `module`, `callId` — never
stdout, which is the response channel. Nest's default logger writes to stdout, so the
Nest template ships `JsonLoggerService` instead. Details in `spec/CONVENTIONS.md` §8;
the rules an agent must follow are in `AGENTS.md` §3.

**Versions are four separate things:** the contract (`1.0`, major-only for wire
breaks), `manifestVersion` (file format), the module's own semver (major when `output`
breaks a consumer), and the repo's git tags. Full bump table in
`spec/CONVENTIONS.md` §4.

**Packages are pinned exactly. No ranges anywhere.**

```json
"@nestjs/core": "12.6.3"      correct
"@nestjs/core": "^12.6.3"     rejected by the validator
```

Exact versions in `package.json`, `.npmrc` with `save-exact=true`, the lockfile
committed, and `npm ci` in `build` — never `npm install`, which rewrites the lockfile
instead of refusing when it disagrees. Python modules pin with `==`; `tools/` has no
dependencies at all, by design.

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
- Python, plain Node, and NestJS templates
- scaffolder that verifies its own output
- NestJS module template, scaffold-verified end to end
- 77-test suite with negative fixtures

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
