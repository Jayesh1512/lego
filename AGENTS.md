# AGENTS.md

Rules for any agent working in this repository. Read this before touching code, and
follow it even when a shortcut looks harmless — every rule here exists because
breaking it has a cost that shows up later, in someone else's module.

Two agents working in parallel must produce changes that merge cleanly and that
neither has to guess about. That is the point of this file.

---

## 0. Orient in 60 seconds

This repo is **a contract and the machinery that enforces it.** It is not an
application.

```
spec/       what is true          (normative documents)
tools/      proves it             (validator + scaffolder)
templates/  shows it working      (starting points, correct by construction)
examples/   runs today            (modules that conform)
tests/      proves the proof      (start with the 77-test suite; half of it is
                                 modules that MUST fail)
```

Read, in this order, before your first edit:

1. `spec/CONTRACT.md` — the wire protocol
2. `spec/MANIFEST.md` — `lego.json`
3. `spec/CONVENTIONS.md` — folders, filenames, tests, versions, packages
4. `tools/lego_conform.py` — the executable version of all three
5. `README.md` — the reasoning and the measured numbers

The single invariant everything descends from:

> A module is a program that reads one JSON request on stdin and writes one JSON
> response on stdout. An app runs modules; it never imports them.

---

## 1. Contract invariants — never break these

These are normative. Changing any of them is a contract discussion, not a code
change. Do not "improve" them in passing.

1. **One request in, one response out.** Exactly one JSON object on stdin, exactly
   one on stdout, per invocation. Never add a second channel, a side file, an env
   var handshake, or a socket. `env` is an explicit allowlist, not inherited.

2. **stdout is the response channel and carries nothing else.** All logging goes to
   stderr. A module whose stdout is not pure JSON is broken, and the validator must
   never try to *find* the envelope inside noise — it fails the module instead.

3. **The envelope is authoritative; exit codes are advisory.** Node, Python, Go and
   Rust all exit `1` on an uncaught exception — the same code the contract assigns
   to a handled error. Classify on the presence of a valid envelope, always. Any
   code that branches on the exit code before checking the envelope is a bug.

4. **Errors are data; crashes are bugs.** A handled failure is `status: "error"`
   with a stable `SCREAMING_SNAKE` code, a message, and an honest `retryable`.
   Never report `ok` for something that did not happen.

5. **Unknown fields must be tolerated.** New optional envelope fields may be added
   without a major version bump *only because* modules ignore what they don't know.
   Never make an unknown field fatal.

6. **Input is always an object.** Never null, never a scalar.

7. **`command` is an argv array, never a shell string.** No `sh -c`, no globs, no
   pipes, no metacharacters. This is a security boundary, not a style preference.

8. **`effects` is enforced, not documentary.** If a module writes to disk, that path
   must be declared. A compiled module that writes `dist/` declares `fs:dist/**`.

9. **`nondeterministic: true` is a claim with a price.** Apps disable replay and
   caching for such modules. Never set it to excuse sloppiness.

10. **`ops` is the public surface, and op names are permanent.** The keys under `ops`
    are what the module can *do* and the only thing an app calls by name. They are
    lowercase `snake_case`, `run` is mandatory, and renaming one breaks every caller —
    it is a major version event, exactly like renaming a module id. Discover them with
    `tools/lego_inspect.py`, never by opening `lego.json` by eye.

11. **The token vocabulary belongs to the app.** `kindConsumes`/`kindProduces` are
    lowercase snake_case nouns with no version suffix. This repo never defines a
    fixed vocabulary — only its shape.

---

## 2. Rules for `tools/`

1. **stdlib only.** `lego_conform.py` and `lego_new.py` use the Python standard
   library and nothing else. A validator you cannot run without installing
   something is not a validator. Do not add a dependency; if a check needs one,
   the check is wrong for this repo.

2. **Python 3.9+ compatible.** No `match`, no `X | Y` at runtime in evaluated
   positions, no 3.11+ stdlib. `from __future__ import annotations` is fine.

3. **Exit codes of the tools themselves:**
   - `lego_conform.py`: `0` conforms, `1` violates the contract, `2` could not run
     the check (bad path). Never conflate these — a test harness depends on them.
   - `lego_new.py`: `0` created, `1` generated module failed conformance (template
     is broken), `2` bad arguments.

4. **No network, ever.** No check may call a remote service. The suite must run on
   a plane.

5. **No side effects outside the target directory.** The validator runs modules in
   their own `cwd` and must not write into the repo.

---

## 3. Rules for logging

Logging is diagnostics. It is **not** a data channel: the envelope carries everything
the app needs, and an app that greps stderr to decide something has found a missing
envelope field. Full normative detail is `spec/CONVENTIONS.md` §8.

The one rule that breaks the contract if you get it wrong:

> **All logs go to stderr. Never stdout.** stdout is the response channel, and a
> single stray line there turns a successful call into an unreadable crash.

1. **Never `print`, `console.log`, or `System.out` for a log.** Use the module's
   logger. stdout carries one JSON object and nothing else, ever.

2. **Log lines are JSON Lines** — one JSON object per line, on stderr. Prose,
   multi-line tracebacks and pretty-printed objects are not log records.

3. **Every record has `ts`, `level`, `msg`, `module`**, plus `callId` once the
   envelope has been read. `ts` is RFC 3339 UTC with milliseconds. `module` is the
   manifest `id`. `callId` is what lets an app attribute a line to a call.

4. **`msg` is a short human sentence** — lowercase start, no trailing period, no PII.
   Never a JSON blob: put structured detail in extra fields, not inside `msg`.

5. **Four levels only: `debug`, `info`, `warn`, `error`.** Use `info` for the normal
   story of a call ("fetched 42 rows"), `warn` for degraded-but-proceeding, `error`
   for a handled failure being reported. `debug` is off by default.

6. **Level comes from `context.env.LEGO_LOG_LEVEL`, defaulting to `info`.** Read it
   from `context.env` — never from the ambient environment, per CONTRACT §2.

7. **Logging never changes behaviour.** A failed write to stderr must not fail the
   call. Wrap the write; swallow its exceptions.

8. **Cap the volume.** 1000 records per call. A runaway loop must not turn a 40 ms
   call into a timeout, and the app's log pipeline is not your scratchpad.

9. **Never log secrets or PII.** No tokens, keys, passwords, cookies, `Authorization`
   headers, or whole records that may contain PII. Log a stable id instead. The
   provided loggers auto-redact keys matching `password`/`token`/`secret`/
   `authorization`/`cookie`/`apikey`, but do not rely on that alone.

10. **An `error` log is not an error envelope.** A handled failure does both: log the
    detail to stderr *and* return `status: "error"` with a code. Returning only the
    log line means the app sees a success.

11. **Never parse stderr for control flow.** If a caller wants to branch on a log
    line, the contract is missing a field — add it to `output` or `error` instead.

12. **NestJS: never `logger: false`.** Nest's default `Logger` writes to stdout and
    will corrupt the envelope. Use the template's `JsonLoggerService`, which writes
    JSON Lines to stderr and demotes Nest's own lifecycle chatter to `debug`. Turning
    logging off to avoid the problem silently discards every diagnostic.

13. **Use the provided logger; do not write another.** `log.py`, `log.js` and
    `log.service.ts` in the templates already implement all of the above, including
    redaction, the volume cap and the callId. If you need a behaviour they lack, fix
    the shared template so every module gets it.

14. **Do not log whole inputs or outputs** by default. They are large, may contain
    PII, and the app already has them. Log counts, ids and durations.

15. **Never emit colour from a module.** No ANSI escapes to stdout, to stderr, or
    inside a record. That includes "just for local debugging" — it ships. Colour is
    applied by the presenter, which is the only layer that knows whether a human is
    looking. The repository ships one: pipe stderr through `tools/lego_log.py`.

16. **When to use which level.** `debug`: detail you would only want while
    investigating (cache hits, retry counts, parsed sizes). `info`: the normal story
    of one call — started, fetched N rows, finished. `warn`: degraded but proceeding —
    a page timed out and the run continued. `error`: a handled failure you are about
    to report in the envelope. If you cannot say which of these a line is, it is
    `debug`.

17. **Level and colour are separate decisions.** The level is data and lives in the
    record. The colour is styling and lives in the presenter's palette
    (`spec/CONVENTIONS.md` §8.7: debug dim, info cyan, warn yellow, error bold red).
    Never encode a level by colour alone — the record must be readable with colour
    stripped.

**Enforcement.** Two hard failures and two warnings.

- `runtime: stdout carries no log noise` — **fail**. A module that writes anything
  but the envelope to stdout is broken.
- `logging: stderr is structured JSON lines` — **warning**. Runtimes emit their own
  non-JSON chatter, and that must not fail an otherwise conforming module.
- `logging: stderr carries no ANSI escapes` — **warning**. A runtime may colourise its
  own output; the module still must not add colour itself.

A warning is a signal to look, not a pass to ignore.

---

## 4. Rules for type safety

The schemas are the only description of a module's data. Never hand-write a shape that
could disagree with them. Full detail: `spec/CONVENTIONS.md` §9.

1. **Do not hand-write dict shapes, interfaces or typedefs for input or output.** They
   are generated into `src/wire.<ext>` from `schemas/` by `tools/lego_types.py`. A
   hand-written twin is a shape that will drift, and drift is silent.

2. **Never edit `src/wire.<ext>`.** It is marked GENERATED. Change the schema, then
   regenerate. The validator fails a module whose generated types are stale.

3. **Regenerate in the same commit as the schema change.** A stale wire file types
   fields that no longer exist — worse than having no types at all.

4. **Validate at the boundary, and only there.** `validate_input` runs once in `main`
   before the service is called. Do not sprinkle validation through the service: the
   boundary is the one place that knows the schema and the one place that fails with a
   report.

5. **Bad input is the caller's mistake** (`BAD_INPUT`, exit 2, `details.problems`).
   **Off-schema output is ours** (`INTERNAL`, exit 1). Never return a valid-looking
   envelope over output that failed its own schema — say it failed.

6. **Type the service, not just the dicts.** `run(self, payload: RunInput) -> RunOutput`
   in Python, `async run(payload: RunInput): Promise<RunOutput>` in TypeScript, JSDoc
   `@param {import('./wire').RunInput}` in JS. That is what makes the editor useful.

7. **When a constraint cannot be expressed, say so.** The generator reports unsupported
   schema keywords on stderr and types them loosely. If you add a schema keyword, check
   that the generator supports it and add it to the supported list — do not let it be
   silently ignored.

8. **Do not change the wire filename.** `src/wire.<ext>` avoids shadowing the standard
   library's `types` module, because `src/` is `sys.path[0]` when a module runs.

---

## 5. Rules for checks (the validator)

**Check names are an API.** Tests assert exact strings; humans read them in CI logs.
Renaming a check is a breaking change — add a new one, deprecate the old deliberately.

1. **Every check needs a subject that FAILS it.** A check with no failing fixture is
   unproven. A validator that accepts everything passes every happy-path test, which
   is exactly why half of `tests/fixtures/` is deliberately broken.

2. **Every check needs a subject that PASSES it.** A check that rejects everything
   is equally useless. `examples/` is the passing set.

3. **Never weaken a check to make something pass.** No `skip` on error, no catching
   the exception that means the module is broken, no falling back to a looser
   interpretation. If a check is wrong, fix the check and say why in the commit.

4. **Fail loudly when the validator cannot verify.** If input can only be
   synthesised (no `exampleInput`), say so. If a schema uses a keyword the bundled
   subset validator does not enforce, report it via `unsupported_keywords()`.
   Silently ignoring is a false pass and is the worst failure mode available.

5. **The test subject must be valid, not invented.** Build sample input from the
   module's own `inputSchema` (`synthesize()`), or use its declared `exampleInput`.
   Never send a hardcoded placeholder — the first version of this validator did and
   wrongly failed correct modules with strict schemas.

6. **A check must not depend on a module doing more than the contract requires.**
   The validator proves composability, never correctness. Do not fail a module
   because it computes something you find odd.

7. **Probes must be schema-neutral.** The 256 KiB streaming probe pads with
   whitespace *inside* the JSON object. Padding after the object does not work — the
   closing brace still arrives in the first 64 KiB chunk and a naive reader passes.

---

## 6. Rules for templates and examples

1. **A template must scaffold and conform with zero edits.** `lego_new.py` verifies
   its own output. If you change a template, run the suite.

2. **Never hand-edit generated output.** No `dist/`, no `node_modules/`, no built
   artefacts committed. `.gitignore` covers the usual suspects; do not add to it
   without thought.

3. **Templates are plumbing plus a marked work area.** `main.ts` / `main.js` /
   `main.py` exist to be copied, not read; the `# ---- do the work here ----` block
   is the only part a user is meant to touch. Keep that boundary.

4. **A compiled template must declare `build`.** If a module cannot run from a
   fresh clone, its manifest says how to prepare it, and it declares the `fs:` paths
   that building writes.

5. **Examples are modules a reader can learn from.** `textstats-module` exists to
   show the async + streaming-stdin pattern in full. When adding an example, add one
   that teaches something the existing ones do not.

---

## 7. Rules for tests and fixtures

1. **stdlib `unittest`, offline, fast.** The suite must finish in seconds.

2. **Negative cases carry the weight.** Most tests assert that something is
   *rejected*. A new test that only asserts a happy path is probably worth less than
   the fixture it replaces.

3. **Each fixture is broken for exactly one reason**, and its `description` in
   `lego.json` states which. Do not pile defects into one fixture — a test that
   cannot name the failure it caught is not a test.

4. **Regression tests name the bug they prevent.** See
   `test_crash_is_not_reported_as_a_handled_error` and
   `test_property_names_are_not_keywords`. The docstring states what went wrong.

5. **Fix stale assertions the moment you rename anything.** Tests referencing check
   names fail loudly by design; do not silence them by loosening the assertion.

---

## 8. Rules for spec changes

0. **`spec/CONVENTIONS.md` is as normative as `CONTRACT.md`.** Folder layout, file
   naming, test shape, version bumps and package pinning all live there. Changing a
   convention means changing its enforcement and its row in §11 of that document.

1. **Spec and enforcement move in the same commit.** A rule in `spec/` that
   `lego_conform.py` does not check will rot; a check with no spec line is a rule
   nobody agreed to. If you cannot do both, do neither.

2. **Clarifications are not versions.** Making the envelope-vs-exit-code rule
   explicit changed no wire format, so it did not bump `1.0`. Breaking the wire
   format bumps the major.

3. **A major bump means old modules must be refused**, not silently run. Both sides
   exchange `contract` at runtime for exactly this.

4. **Manifest and contract versions are independent.** `manifestVersion` describes
   the file format; `contract` describes the wire.

5. **Document `build`, `effects` and limits when you add them.** `spec/MANIFEST.md`
   carries an explicit invalid-manifest list; keep it in sync or the list becomes
   fiction.

---

## 9. Working agreement for two agents

Follow this and neither of you will spend a turn untangling the other's diff.

### 9.1 Announce your file set before editing

State the files you intend to touch. If another agent is in a file you need, stop
and coordinate — do not both edit it and hope.

### 9.2 Ownership: single-writer files

Some files are shared and conflicts there are expensive. One writer at a time:

| File | Why it conflicts |
|---|---|
| `tools/lego_conform.py` | The check list is linear; two agents inserting checks collide |
| `README.md` | Section structure; two agents rewriting one section is a merge mess |
| `spec/CONTRACT.md`, `spec/MANIFEST.md` | Normative — never rewrite, only extend |
| `tests/test_conformance.py` | Test bodies are self-contained; add, don't restructure |

Everything else has natural boundaries: one directory per fixture, one directory per
template, one file per module. **Prefer adding a new file to editing a shared one.**

### 9.3 Hotspot protocol

If you must edit a single-writer file:

1. Add at the **end** of the relevant block, never in the middle.
2. Make the smallest edit that works.
3. If you find yourself in the same file as another agent's change, note it in your
   commit message and in your handoff: `hotspot: tools/lego_conform.py — added
   streaming probe; check numbering shifted`.

### 9.4 Commit messages go through a file, never a shell string

A commit message written inline is a shell string, and backticks in it are command
substitution, not punctuation. A message containing a code-quoted word silently
commits without that word — it is executed and vanishes. This has already happened
once in this repository, which is why the rule is here.

Write the message to a file and use `-F`:

```bash
# wrong: the shell eats anything in backticks
git commit -m "ops: a quoted word here is executed"

# right
git commit -F /tmp/msg.txt          # written with the write_file tool
```

The same applies to any prose passed through the shell: `$`, backticks and `!` are all
interpreted. Prefer writing a file over quoting a string.

### 9.5 Diffs

1. **Never reformat, reorder, or "tidy" code you were not asked to change.** It
   destroys mergeability for no benefit.
2. **One concern per commit.** "Add template" and "fix unrelated typo" are separate
   commits.
3. **Never restructure a shared document to add a section.** Append.
4. **Do not revert another agent's work to make yours pass.** If their change breaks
   yours, say so.

### 9.6 Division that works well here

The repo decomposes cleanly along these lines:

- **Contract work** — `spec/`, validator checks, fixtures for those checks.
- **Module work** — `templates/`, `examples/`, `lego_new.py`.

Two agents can run these in parallel almost without touching each other, *if* the
contract agent lands its rule in both `spec/` and `lego_conform.py` in one commit.

### 9.7 Handoff

When you finish, state in plain terms:

- what you changed and why
- what you verified, with the actual command output
- what you did **not** do, and what a next agent should not assume works

Never claim verification you did not run.

---

## 10. Definition of done

Run these before declaring anything finished. All must pass.

```bash
# 1. the suite (all test files, not just one)
python3 -m unittest discover -s tests -p 'test_*.py'
#   equivalently, each file on its own:
#   python3 tests/test_conformance.py && python3 tests/test_conventions.py

# 2. every example conforms
python3 tools/lego_conform.py examples/echo-module
python3 tools/lego_conform.py examples/uppercase-module
python3 tools/lego_conform.py examples/textstats-module

# 3. every fixture is still rejected (exit 1 expected)
for m in tests/fixtures/*/; do python3 tools/lego_conform.py "$m" >/dev/null; \
  test $? -eq 1 || echo "SHOULD HAVE FAILED: $m"; done

# 4. every manifest parses and the workspace is coherent
python3 tools/lego_inspect.py . --brief

# 5. the scaffolder produces conforming modules in every language
python3 tools/lego_new.py /tmp/a --id t.py --title T --lang python
python3 tools/lego_new.py /tmp/b --id t.node --title T --lang node
python3 tools/lego_new.py /tmp/c --id t.nest --title T --build   # needs network
```

Task-specific additions:

- **New check** → plus a fixture that fails only that check, and a test naming it.
- **New template** → plus a test that scaffolds it and asserts conformance.
- **Spec change** → plus the matching validator change, in the same commit.
- **New example** → plus it conforming in the run above.

---

## 11. Forbidden

- Adding a dependency to `tools/`.
- **Any dependency that is not an exact version.** No `^`, `~`, `>=`, `*`, `latest`,
  `workspace:`, `file:`, or git/URL specs — see `spec/CONVENTIONS.md` §5. Pinning is
  enforced by the validator, not left to review.
- `npm install` in a `build.command`. It is `npm ci` — `install` rewrites the
  lockfile, `ci` refuses to run when it disagrees with `package.json`.
- Adding a daemon, socket, or `serve` mode. Invocation is per-call; that is the
  design, and the measured cost is documented.
- Making an app import a module. Ever.
- A check that skips itself when the module misbehaves. That is the bug.
- Committed `dist/`, `node_modules/`, or built artefacts.
- Hardcoded placeholder input in the validator.
- Any check that needs the network.
- Weakening a check to turn a red suite green.
- Reporting verification you did not run.
- Rewriting normative prose in `spec/` to make your implementation correct.

---

## 12. Where things go

| You are adding | It goes |
|---|---|
| A rule about the wire | `spec/CONTRACT.md` + a check |
| A manifest field | `spec/MANIFEST.md` + the invalid-manifest list |
| A starting point | `templates/<lang>/` + a scaffolder test |
| A worked example | `examples/<name>-module/` |
| A rejection case | `tests/fixtures/<name>-module/` + a test |
| A new tool | `tools/`, stdlib only, documented in `README.md` |
| Reasoning, measurements | `README.md` |

---

## 13. Non-goals

Do not build these unless the human asks. They were deferred deliberately, because
they must be written *against* a proven contract:

- **composer** — scanning modules, matching tokens, executing a graph
- **app runtime** — retries, deadlines, effect enforcement, run records
- **registry** — publish and discover modules

If you find yourself building one, stop and say so.
