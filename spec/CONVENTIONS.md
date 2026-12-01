# Conventions

Version: `1.0` — normative for this repository.

`spec/CONTRACT.md` governs how a module *behaves on the wire*. This document governs
everything around it: where files live, what they are called, how they are tested,
how versions are chosen, and which package versions may appear. It is binding for the
framework itself and for every module built with it.

Every rule here is either **enforced** by `tools/lego_conform.py` or a test, or it is
marked **convention** and enforced by review. An unenforced rule is listed in §8 with
the reason, so nobody has to guess which kind they are reading.

---

## 1. Folder structure

### 1.1 The framework repository

```
lego/
  AGENTS.md              rules for agents; no code
  README.md              why it exists, how to use it, measurements
  spec/
    CONTRACT.md          the wire protocol          (normative)
    MANIFEST.md          lego.json                  (normative)
    CONVENTIONS.md       this file                  (normative)
  tools/
    lego_conform.py      the validator
    lego_new.py          the scaffolder
  templates/
    nest/                default for the Node family
    node/                plain JS
    python/              stdlib only
  examples/
    <name>-module/       module that conforms today
  tests/
    test_*.py            the suite
    fixtures/
      <name>-module/     module that MUST be rejected
  .gitignore
```

Rules:

1. **Nothing in `spec/` is executable.** Normative prose only.
2. **Nothing in `tools/` imports from a template, example, or fixture.** Tools stand
   alone and run from any working directory.
3. **`tests/` never contains a module that is expected to conform.** Conforming
   subjects live in `examples/`. This keeps "the suite is allowed to fail" separate
   from "these modules are known good".
4. **No new top-level directory** without adding it to this section and to `README.md`
   in the same commit.

### 1.2 A module

Every module, in every language, has the same shape:

```
<anything>-module/
  lego.json                     REQUIRED. The manifest. Exactly this name.
  schemas/
    run.input.json              REQUIRED for the 'run' op.
    run.output.json             REQUIRED for the 'run' op.
  src/
    main.<ext>                  REQUIRED for interpreted modules: the entry point.
  package.json                  REQUIRED for Node/TS modules.
  package-lock.json             REQUIRED for Node/TS modules.
  .npmrc                        REQUIRED for Node/TS modules.
  tsconfig.json                 REQUIRED for TypeScript modules.
  dist/                         GENERATED. Never committed.
  node_modules/                 GENERATED. Never committed.
```

1. **One entry point per module.** `src/main.<ext>` for interpreted modules;
   `dist/main.js` for a compiled one, produced by a declared `build`.
2. **The manifest is always `lego.json`, lowercase, at the root.** No variants, no
   `module.json`, no `lego.config.json`.
3. **`ops` is the module's capability surface.** Those keys are what the module can
   *do*, and they are the only thing an app calls by name. Op names are lowercase
   `snake_case` (`^[a-z][a-z0-9_]*$`), `run` is mandatory, and renaming an op is a
   breaking change for every app that calls it — treat it as a major version event.
   List them with `tools/lego_inspect.py <module-dir>`, never by reading JSON by hand.

4. **Schema filenames are `<op>.<direction>.json`**, where direction is `input` or
   `output`. An op named `score` has `score.input.json` and `score.output.json`.
5. **Generated output is never committed.** `dist/`, `node_modules/`, `__pycache__/`,
   `*.pyc`. If a build artefact is needed to run, it is produced by `build`.
6. **A module does not read files above its own directory.** Everything it needs is
   in `input`; everything it writes is declared in `effects`.

---

## 2. File naming

| Kind | Pattern | Example |
|---|---|---|
| Directory | `lowercase-with-hyphens` | `textstats-module` |
| Example / fixture directory | `<name>-module` | `uppercase-module` |
| Template directory | bare language name, no suffix | `nest`, `node`, `python` |
| Python file | `snake_case.py` | `lego_conform.py` |
| Python test | `test_<subject>.py` | `test_conformance.py` |
| JavaScript file | `lowercase-with-hyphens.js` | `main.js` |
| TypeScript file | `<name>.<role>.ts` (Nest idiom) | `app.module.ts`, `uppercase.service.ts` |
| JSON Schema | `<op>.<direction>.json` | `run.input.json` |
| Manifest | `lego.json` | — |
| Markdown | `UPPER.md` for top-level docs, `lower.md` elsewhere | `AGENTS.md`, `templates/nest/README.md` |
| Module id | `vendor.module` — lowercase, dotted, ≥2 segments | `acme.textstats` |

Rules:

1. **No spaces, no uppercase in directories or code files.** Uppercase is only for
   top-level documentation files, which humans scan by eye.
2. **No version numbers in filenames.** `util_v2.py` is a bug; version lives in the
   manifest.
3. **A test file is named for its subject, not its kind.** `test_conformance.py`
   tests conformance; `tests/test_units.py` is a failure to name a subject.
4. **Module ids are permanent.** Renaming one is a breaking change for every app that
   wired it, and must be treated as a major version event.

---

## 3. Tests

Four kinds of code exist here, and each has its own required shape. "It passes" is not
the standard; **each kind of code must be proven the way that kind can be wrong.**

### 3.1 Tool code (`tools/*.py`)

- Location: `tests/test_<tool>.py`. stdlib `unittest` only. No network, no sleeps.
- **Required cases for every new behaviour:**
  1. one that exercises it correctly,
  2. one that proves it rejects the thing it exists to reject,
  3. one regression test, named for the bug, with a docstring stating what went wrong.
- **Assert on exit codes and check names**, because both are APIs (§4.3).
- **Never mock the module under test.** Modules here are processes; spawn them. A
  mocked spawn proves nothing about the contract.

### 3.2 A validator check

- Location: a `Report.add()` call in `lego_conform.py`, plus a test in
  `tests/test_conformance.py`.
- **Required: a fixture that fails only that check.** The fixture's `description` in
  `lego.json` states the single defect. A check with no failing fixture is unproven.
- **Required: a subject that passes it.** At least one of `examples/`.
- **Check names are an API.** Renaming is a breaking change; add and deprecate.

### 3.3 A lego module (any language)

Two layers, both required:

1. **Conformance** — proven by `tools/lego_conform.py`, not by a test you write. Do
   not re-implement the contract in a module's own test suite.
2. **Behaviour** — one test asserting the module actually computes what it claims.
   See `test_uppercase_module_actually_uppercases`. Conformance is composability;
   it is not correctness, and they are different failures.

### 3.4 A template

- Location: `tests/test_conformance.py`, class `Scaffolder`.
- **Required: scaffold it, assert it conforms, and invoke it once.**
- A compiled template is scaffolded with `--build` in the Definition of Done, and
  without `--build` in the fast suite (no network in the suite).

### 3.5 Documentation

- Location: class `Documentation`.
- Docs are tested for **accuracy, not prose**: paths referenced must exist, stated
  test counts must match, required sections must be present.
- A rules file that has quietly become false is worse than no rules file.

### 3.6 Universal rules

1. Offline. No test may reach the network.
2. No `sleep`. If you need to wait, you are testing the wrong thing.
3. No hardcoded absolute paths. Everything resolves from `ROOT` in the test.
4. Tests must pass in any order. No shared mutable state between tests.
5. One behaviour per test, named for the behaviour, not `test_1`.

---

## 4. Versioning

Four independent versions exist. Conflating them is the most common versioning bug
here, so they are listed separately.

### 4.1 Contract version — `spec/CONTRACT.md`

`1.0`. Shared-major compatibility: a module and an app must agree on the major.

| Change | Bump |
|---|---|
| New optional envelope field | none (modules ignore unknown fields) |
| Clarification of existing prose | none |
| Making an existing rule executable | none |
| Removing or retyping a field, changing a status, changing exit semantics | **major** |

Bumped only in `spec/CONTRACT.md` and `lego_conform.py` **in the same commit**.

### 4.2 Manifest version — `manifestVersion`

`"1"`. Describes the *file format* only. A change here is independent of the wire.
Never bump it for a new optional field; bump it when the file's structure changes.

### 4.3 Module version — `version`

Semver, chosen by what breaks a **consumer of `output`**:

| Change | Bump |
|---|---|
| `output` field removed, renamed, or retyped | **major** |
| new **required** input field | **major** |
| an `op` removed | **major** |
| `effects.destructive` becomes `true` | **major** |
| a new `op` added | minor |
| a new **optional** input field, new optional `output` field | minor |
| internal fix, perf work, no schema change | patch |

A module that becomes `nondeterministic` when it was not is a **minor** bump with a
loud note: apps may have been caching it.

### 4.4 Framework version — git tags

Tags on this repository are `vX.Y.Z`:

| Change | Bump |
|---|---|
| contract major bump | **major** |
| new check, new template, new example (existing modules unaffected) | minor |
| docs, new fixture, refactor with no behaviour change | patch |

### 4.5 Package versions

**Exact, pinned, no exceptions.** See §5.

---

## 5. Package management

The rule, in one line: **every dependency is pinned to its exact resolved version, and
the same exact version is used everywhere. No ranges. No variety.**

### 5.1 Node and TypeScript modules

1. **`package.json` carries exact versions only** — `"12.6.3"`, never `"^12.6.3"`,
   `"~12.6.3"`, `">=12"`, `"*"`, or `"latest"`.
2. **`.npmrc` is committed** with:
   ```
   save-exact=true
   package-lock=true
   engine-strict=true
   ```
   `save-exact` stops a future `npm install <pkg>` from reintroducing a caret.
3. **`package-lock.json` is committed.** It is the actual guarantee; `package.json`
   exactness plus a lockfile is what makes an install reproducible.
4. **`build.command` is `npm ci`, never `npm install`.** `ci` fails if the lockfile and
   manifest disagree, which is exactly the check you want. `install` would silently
   rewrite the lockfile.
5. **`engines.node` is declared** so an incompatible runtime fails early, not at a
   decorator error halfway through a run. **`engines` is a range on purpose and is
   exempt from this section:** `">=20.0.0"` describes which runtimes are compatible,
   not which artefact gets installed. Never pin `engines` to an exact version —
   `"20.0.0"` would refuse to install on the maintainer's own Node 26. §5 pins
   dependency specifiers, and nothing else.
6. **No `git:` / `http:` / tarball dependencies.** They cannot be pinned by version.
7. **No `workspace:` or `file:` ranges in a module.** A module is self-contained.
8. **Lockfile diffs are reviewed like code.** An unexplained lockfile change is a
   supply-chain event, not noise.

### 5.2 Python

1. **`tools/` has no dependencies at all.** Standard library only, 3.9+. There is no
   `requirements.txt` in `tools/`, and adding one is a design error.
2. **A Python module that needs packages pins them exactly** in `requirements.txt`:
   ```
   requests==2.32.3
   ```
   Forbidden in that file: `>=`, `~=`, `!=`, `*`, unpinned names, `-e`, git URLs.
3. **`pip install -r requirements.txt` is the only install**, run from the module's
   own directory. No global installs.
4. **Vendoring is forbidden** unless the vendored code is committed with its license,
   and the reason is recorded in the module's `description`.

### 5.3 The framework itself

`tools/` and `tests/` have zero third-party dependencies and therefore nothing to pin.
This is deliberate: a validator that needs an install is a validator that stops running.

### 5.4 Enforced

`lego_conform.py` fails a module whose `package.json` contains any non-exact version,
or which lacks a lockfile. Any Python module with a `requirements.txt` containing a
range fails the same way. See §11.

---

## 6. What "exact" means

Accepted: `1.2.3`, `1.2.3-beta.1`, `2024.11.0`

Rejected: `^1.2.3`, `~1.2.3`, `>=1.2.3`, `<2`, `1.x`, `1.2.*`, `*`, `latest`,
`next`, `workspace:*`, `file:../x`, `git+https://...`, `https://...tgz`

A pre-release is exact. A tag is not, because a tag can move.

This applies to **dependency specifiers only** — `dependencies`, `devDependencies`,
`optionalDependencies`, `peerDependencies`, and Python `requirements.txt`. It does not
apply to `engines`, which expresses runtime compatibility rather than a resolved
artefact.

---

## 7. Code structure

Every module, in every language, is **ports and adapters**. The shape is identical;
only the idiom changes. This is not decoration: it is what makes the work testable
without spawning a process, and liftable into a server without a rewrite.

```
src/
  main.<ext>        BOUNDARY. Reads stdin, builds the logger, constructs the
                    service with default adapters, dispatches one op, writes the
                    envelope, sets the exit code. NO business logic. Never edited
                    to add a feature.

  service.<ext>     DOMAIN. One class. One public method per op. Depends only on
                    the interfaces in ports.<ext>. Raises typed errors, never
                    formats an envelope and never writes to a stream.

  ports.<ext>       INTERFACES. What the service needs from the outside world.
                    Python: typing.Protocol. TypeScript: abstract class used as a
                    DI token. JS: JSDoc typedefs. No implementations here.

  adapters.<ext>    IMPLEMENTATIONS of ports: an HTTP client, a file reader, a
                    clock. The only place that touches the network or disk, and
                    therefore the only place that must match `effects`.

  errors.<ext>      One exception type carrying a stable error code, a message and
                    a retryable flag. The boundary converts it to an error
                    envelope; nothing else knows the wire format.

  log.<ext>         Structured logger, stderr only. See §8.
```

Rules:

1. **`main` never contains domain logic.** If you are adding an `if` about the
   module's subject to `main`, it belongs in `service`.
2. **`service` takes its collaborators in the constructor** and knows only their
   interface. A service that imports a concrete HTTP client cannot be tested and
   cannot be promoted.
3. **`service` never touches stdin, stdout, or the clock directly.** Time comes from
   a `Clock` port if it matters, so the service stays deterministic.
4. **One public method per op.** `run` is mandatory; `score`, `enrich` etc. are
   additional methods on the same class, not additional classes. A module with two
   ops has one service with two methods — see CONTRACT §9.
5. **Adapters are constructed in `main`, not inside the service.** That is the
   whole point of the interface: the default wiring lives at the edge.
6. **No module-level mutable state.** A class instance per call. Module globals make
   concurrency and replay unsafe.
7. **Errors are typed, not strings.** `raise LegoError("SOURCE_UNAVAILABLE", ...)` /
   `throw new LegoError('SOURCE_UNAVAILABLE', ...)`. The boundary is the only place
   that knows a code becomes JSON.
8. **NestJS modules follow the same shape**, with the framework supplying the wiring:
   `service.ts` is `@Injectable()`, ports become abstract-class tokens, adapters are
   providers listed in `app.module.ts`. `main.ts` still holds no domain logic.

Naming, so two agents produce identical files:

| Concern | Python | JS | TypeScript (Nest) |
|---|---|---|---|
| Boundary | `main.py` | `main.js` | `main.ts` |
| Domain | `service.py` → `TaskService` | `service.js` → `TaskService` | `service.ts` → `TaskService` |
| Interfaces | `ports.py` → `HttpPort` | `ports.js` → `HttpPort` | `ports.ts` → `HttpPort` (abstract) |
| Implementations | `adapters.py` → `HttpAdapter` | `adapters.js` | `adapters.ts` |
| Errors | `errors.py` → `LegoError` | `errors.js` | `errors.ts` |
| Logging | `log.py` → `Logger` | `log.js` → `Logger` | `log.service.ts` → `JsonLoggerService` |

Class names are `PascalCase` in all three. Files are `snake_case.py` and
`lowercase.js` per §2; TypeScript keeps Nest's `<name>.<role>.ts`.

---

## 8. Logging

Logging exists for humans and for the app's diagnostics. It **never** carries data the
app depends on — the envelope does that. Getting this wrong is how a module reports
success while having failed.

### 8.1 The rule

1. **All logs go to stderr. Never stdout.** stdout is the response channel; a single
   log line there destroys the envelope. This is CONTRACT §1 and it is enforced.
2. **Log lines are JSON objects, one per line** (JSON Lines). Not prose, not `print`,
   not `console.log`. Machinery must be able to parse them without guessing.
3. **The app must never parse stderr for control flow.** Diagnostics only. If you
   find yourself grepping stderr to decide something, the envelope is missing a field
   and that is the bug.
4. **Logging never changes behaviour.** A failed `write` to stderr must not fail the
   call. Wrap it.
5. **Volume is capped.** Default 1000 records per call; beyond that the logger drops
   silently. An unbounded loop can otherwise turn a 40 ms call into a timeout.

### 8.2 Record shape

```json
{"ts":"2026-12-01T09:14:02.113Z","level":"info","msg":"fetched companies",
 "module":"acme.sourcer","callId":"01J8ZK4Q...","count":42}
```

| Field | Required | Notes |
|---|---|---|
| `ts` | yes | RFC 3339 UTC, millisecond precision, `Z` suffix. |
| `level` | yes | `debug` \| `info` \| `warn` \| `error`. Nothing else. |
| `msg` | yes | Short human sentence. Lowercase start, no trailing period, no PII. |
| `module` | yes | The manifest `id`. Lets an app attribute a line without the manifest. |
| `callId` | when known | The request's `callId`. Correlates every line to one call. |
| *(extra)* | optional | Domain fields. Must be JSON-serialisable. |

### 8.3 Levels

| Level | Use for | Example |
|---|---|---|
| `debug` | developer detail, off by default | cache hit, retry attempt |
| `info` | the normal story of one call | started, fetched 42 rows, done |
| `warn` | degraded but proceeding | page 3 timed out, continuing |
| `error` | a handled failure being reported | upstream returned 503 |

An `error` log is **not** a substitute for an error envelope. Both happen: log the
detail, return the envelope.

### 8.4 Configuration

The level comes from `LEGO_LOG_LEVEL` in `context.env`, defaulting to `info`. This is
the only environment variable a module reads by convention, and it must be read from
`context.env` — never inherited ambiently, per CONTRACT §2.

### 8.5 Redaction

Never log: tokens, API keys, passwords, cookies, `Authorization` headers, full request
bodies that may contain any of those, or whole records that may contain PII. Log a
stable identifier instead of a record. Key names matching `password`, `token`,
`secret`, `key`, `authorization`, `cookie` are redacted automatically by the provided
logger; do not rely on that alone.

### 8.7 Colour is presentation, not transport

**A module never emits colour.** Not to stdout, not to stderr, not in a record.

Colour is applied by whoever renders the log to a human, because that is the only
layer that knows whether anything is looking:

- The app aggregates stderr and parses it. Escape sequences are noise there, and an
  escape written before the JSON object makes the line unparseable.
- A record is data. Data carries no terminal styling, and a record captured today must
  render the same in a file, a CI log, a web viewer, and a terminal.
- The decision "is this a terminal" cannot be made correctly by a process whose stdout
  is a pipe by definition — the contract spawns modules with pipes.

So: the module writes plain JSON Lines; the presenter adds colour. This repository
ships one: `tools/lego_log.py`.

```bash
my-module < request.json 2>&1 >/dev/null | python3 tools/lego_log.py
python3 tools/lego_log.py --color=always records.jsonl
python3 tools/lego_log.py --color=never  records.jsonl
```

The presenter honours, in order:

1. `--color=always|never` — explicit wins.
2. `FORCE_COLOR` set — colour on.
3. `NO_COLOR` present (any value, including empty) — colour off.
4. `TERM=dumb` — colour off.
5. otherwise colour only when stdout is a TTY.

The level palette, for anyone building another presenter:

| Level | Label style | Message |
|---|---|---|
| `debug` | dim grey (`[2m`) | dim, recedes |
| `info` | cyan (`[36m`) | default |
| `warn` | yellow (`[33m`) | default |
| `error` | bold red (`[1;31m`) | red (`[31m`) |

A thrown, uncaught exception is a crash, not an `error` record — it gets whatever the
runtime does with stderr, which is outside this contract.

### 8.6 NestJS

Nest's default `Logger` writes to **stdout** and will corrupt the envelope. A NestJS
module must supply a logger service that writes JSON Lines to stderr and pass it to
`NestFactory.createApplicationContext(AppModule, { logger: new JsonLoggerService() })`.
Do not set `logger: false` and call it done — that silently discards diagnostics.

---

## 9. Type safety

The schemas are the only description of a module's data. Type safety here means that
no hand-written shape can quietly disagree with them.

### 9.1 What is generated

`tools/lego_types.py` reads `lego.json` plus the schemas and writes `src/wire.<ext>`:

- **static types** — TypedDict, `interface`, or JSDoc typedef, per op, input and output
- **a runtime validator** — `validate_input(op, value)` returning a list of problems,
  plus `validate_output` for a self-check before replying

The file is **committed**, because a module must run from a bare clone, and it must be
regenerated whenever the schemas change. The validator fails a module whose generated
types are stale: a stale file types fields that no longer exist, which is worse than
having none.

It is called `wire`, not `types`: `src/` is `sys.path[0]` when a module runs, so a
`types.py` there would shadow the standard library's `types` module.

### 9.2 Both layers, and why

| Layer | Catches | Fails |
|---|---|---|
| static types | wrong field names, wrong shapes, wrong types | while you are typing (editor, `tsc`) |
| runtime validator | whatever the app actually sends | at the boundary, with a report |

Static types are erased before execution, so they cannot protect a process that
receives JSON from outside. The runtime validator is the one that matters at the
boundary; the static types are what make the service ergonomic to write. Shipping only
one of the two is a half-answer.

### 9.3 What is checked

The same subset the framework supports everywhere: `type`, `properties`, `required`,
`items`, `enum`, `const`, `additionalProperties`, `minimum`, `maximum`, `minLength`,
`maxLength`. Anything else is reported by the generator on stderr and typed loosely —
never silently dropped.

### 9.4 Failure behaviour

- **Bad input** → `BAD_INPUT`, exit 2, with `details.problems` listing each problem and
  its JSON pointer: `$.text: expected string, got number`. It is the caller's mistake.
- **Off-schema output** → `INTERNAL`, exit 1. That is a bug in the module, and handing
  the app a valid-looking envelope instead would hide it.

### 9.5 Regenerating

```bash
python3 tools/lego_types.py <module-dir>           # write
python3 tools/lego_types.py <module-dir> --check   # exit 1 if stale
python3 tools/lego_types.py <module-dir> --stdout  # inspect without writing
```

`lego_new.py` generates it at scaffold time, from the schemas it just copied, so a new
module is typed before it has a chance to drift.

---

## 10. Changing these conventions

1. Propose the change in `spec/CONVENTIONS.md` **and** its enforcement, in one commit.
2. If a rule cannot be enforced, say so in §11 with the reason and what to look for in
   review. Do not leave a rule silently unenforced.
3. A convention change that invalidates existing modules is a framework **major** and
   must include a migration note in `README.md`.

---

## 11. Enforcement map

Which rule is checked by what. Anything absent from this table is enforced by review.

| Rule | Enforced by |
|---|---|
| `lego.json` present at root | `manifest: parses as JSON` |
| schema naming `<op>.<direction>.json` | `layout: schema filenames follow <op>.<direction>.json` |
| exact package versions | `package: every dependency is pinned exactly` |
| lockfile committed | `package: lockfile is present` |
| `.npmrc` pins `save-exact` | `package: .npmrc sets save-exact=true` |
| `engines` is a range, not pinned | review — pinning it breaks installs on any other Node |
| build output declared in `effects.writes` | `package: build output is declared in effects.writes` |
| no `npm install` in build | `package: build uses npm ci, not npm install` |
| Node/TS has `package.json` | `package: package.json parses` |
| module id shape, dotted | `manifest: id matches dotted namespace` |
| module version is semver | `manifest: version is semver` |
| contract major | `manifest: contract major is 1` |
| log records are JSON Lines (§8) | `logging: stderr is structured JSON lines` (**warning** — runtimes emit their own chatter) |
| stdout carries no logs (§8) | `runtime: stdout carries no log noise` |
| no ANSI escapes from a module (§8.7) | `logging: stderr carries no ANSI escapes` (**warning**) |
| presenter honours NO_COLOR / TTY | `LogPresenter` test class |
| an error log is not an error envelope | review, plus the exit-code check |
| generated types match schemas (§9) | `types: generated types match the schemas` |
| op names are snake_case, `run` present (§1.2) | `manifest: op names are lowercase snake_case` |
| test counts and doc paths | `Documentation` test class |
| stdlib-only tools | review + `tools/` importing nothing |
| no committed `dist/` | `.gitignore` + review |
| directory naming | review |

**Enforced by review, deliberately** (and why): directory naming and "no committed
build output" are trivial to see in a diff and awkward to check without walking the
whole tree on every run. If either starts slipping, promote it to a check.
