# The Lego Module Contract

Version: `1.0`

A **module** is any executable program that reads one JSON request from stdin and
writes one JSON response to stdout. That is the entire contract. The module may be
written in Python, Node, Go, Rust, Bash, or anything else — the runtime never knows
or cares which.

An **app** is a program that composes modules. It does not import them. It runs them.

Nothing else is shared between an app and a module: no in-process state, no shared
memory, no language-specific types, no daemon. The contract is the boundary.

---

## 1. Invocation

```
app ──writes JSON to stdin──▶ module process ──writes JSON to stdout──▶ app
                               (exit code signal)
```

- The app spawns the module's `command` from the manifest.
- The app writes **exactly one** JSON object (the *request envelope*) to the
  module's stdin, then closes stdin.
- The module reads stdin **to EOF**, then writes **exactly one** JSON object (the
  *response envelope*) to stdout, then exits.
- **stdin is a stream, not a single read.** A request larger than the OS pipe
  buffer (64 KiB on macOS and Linux) arrives in several chunks. A module that reads
  one chunk parses small payloads happily and corrupts large ones — a bug that
  hides until real data shows up. Accumulate until EOF.
- The module must not read from a TTY, must not require arguments, must not open
  a socket, and must not prompt.
- stdout carries the response envelope and nothing else. All logging goes to
  stderr.

### Exit codes

| Code | Meaning |
|---|---|
| `0` | Response envelope is present on stdout and `status` is `"ok"` |
| `1` | Module ran and reported a handled failure — envelope on stdout, `status` is `"error"` |
| `2` | Usage/contract violation by the caller — envelope SHOULD be present but may be absent |
| `>= 3` | Crash. The module is at fault. stdout is ignored; stderr is the evidence. |

**The envelope, not the exit code, is authoritative.** Every mainstream runtime —
Node, Python, Go, Rust — exits `1` on an uncaught exception, which is the same code
assigned to a handled error in the table above. An app must therefore look for a
valid envelope *first*, and treat its absence as a crash regardless of what the exit
code claims. The codes above are advisory: useful to humans reading a log, and worth
enforcing as defence in depth, but never the source of truth.

A module that cannot produce an envelope has crashed, and it must not try to fake
one. A module that *can* describe its failure must produce an envelope and exit `1`
— including for internal errors it caught, because catching them means it handled
them.

The app treats a non-zero exit with no parseable envelope as a **crash**, not a
module-reported error. Those are different things and the app must not confuse
them: a reported error is data, a crash is a bug.

---

## 2. Request envelope

Sent by the app on stdin.

```json
{
  "contract": "1.0",
  "callId": "01J8ZK4Q7V9N2M3B4C5D6E7F8G",
  "moduleId": "antseed.sourcer",
  "op": "run",
  "input": { },
  "context": {
    "cwd": "/absolute/working/dir",
    "env": { "ALLOWLISTED_VAR": "value" },
    "deadlineMs": 30000
  }
}
```

| Field | Required | Notes |
|---|---|---|
| `contract` | yes | Contract version the app is speaking. Module must refuse an unknown major version. |
| `callId` | yes | Opaque unique id for this invocation. The module echoes it back. |
| `moduleId` | yes | Must equal the module's own manifest `id`. A mismatch is a wiring bug — module must exit `2`. |
| `op` | yes | Which declared operation to perform. Defaults to `"run"`. Every module must support `"run"`. |
| `input` | yes | Operation-specific payload. Must validate against the declared `inputSchema`. An object, never null. |
| `context` | no | Runtime facts the module may use. `cwd` defaults to the process cwd. `env` is an explicit allowlist — the module must not depend on inheriting the parent's environment. `deadlineMs` is wall-clock budget. |

A module **must** ignore unknown fields rather than fail on them, so the contract
can grow. A module **must not** require any field not listed here.

---

## 3. Response envelope

Written by the module on stdout.

Success:

```json
{
  "contract": "1.0",
  "callId": "01J8ZK4Q7V9N2M3B4C5D6E7F8G",
  "status": "ok",
  "output": { },
  "metrics": { "durationMs": 412 }
}
```

Handled failure:

```json
{
  "contract": "1.0",
  "callId": "01J8ZK4Q7V9N2M3B4C5D6E7F8G",
  "status": "error",
  "error": {
    "code": "SOURCE_UNAVAILABLE",
    "message": "upstream returned 503",
    "retryable": true
  }
}
```

| Field | Required | Notes |
|---|---|---|
| `contract` | yes | Contract version the module implemented. |
| `callId` | yes | Echoed verbatim from the request. The app rejects a mismatch. |
| `status` | yes | `"ok"` or `"error"`. Nothing else. |
| `output` | when `status` is `"ok"` | Must validate against the op's declared `outputSchema`. |
| `error` | when `status` is `"error"` | See below. |
| `metrics` | no | Free-form. `durationMs` is conventional. Never read for control flow. |

`error` object:

| Field | Required | Notes |
|---|---|---|
| `code` | yes | SCREAMING_SNAKE_CASE, stable, machine-matchable. Not a message. |
| `message` | yes | Human-readable. The app may log it verbatim. |
| `retryable` | yes | Whether the app may retry the identical request. Be honest — a wrong `true` causes duplicate side effects. |
| `details` | no | Structured context. Never contains secrets. |

A module must never report `status: "ok"` for something it did not do. Partial
success is either `ok` with explicit partial fields in `output`, or `error`.

---

## 4. Purity and side effects

Every module declares its side effects in its manifest:

```json
"effects": {
  "reads": ["network:https://api.example.com"],
  "writes": [],
  "destructive": false
}
```

- `reads` — external resources it observes. `network:<origin>`, `fs:<path-glob>`,
  `db:<name>`, `process:<cmd>`.
- `writes` — anything it mutates outside its own stdout/stderr.
- `destructive` — `true` if any `writes` entry removes or overwrites data a human
  would miss.

The app may refuse to run a module whose declared writes exceed the app's
permissions. This is the *only* reason `effects` exists: it is a contract, not
documentation. A module that writes outside its declaration is broken.

Modules must write nothing to their own working directory unless that path appears
in `effects.writes`. Scratch files go in a directory the app provides via
`context`, or in the system temp dir with a `callId` prefix, cleaned up by the module.

---

## 5. Determinism

A module must produce byte-identical `output` for byte-identical `input` and
`context`, unless it declares `"nondeterministic": true` in its manifest.

Declare it if the module calls an LLM, reads wall-clock time, uses randomness, or
depends on a remote service whose answer can change. Do not declare it to excuse
sloppiness — apps disable replay and caching for nondeterministic modules, so a
false declaration costs real money.

---

## 6. Errors are data, crashes are bugs

- A network failure, a missing record, a validation rejection, a rate limit — all
  of these are `status: "error"` with an exit code of `1`. The module handled them.
- An unhandled exception, a syntax error, a missing dependency, reading past EOF
  without producing output — these are crashes. Exit non-zero, let stderr carry it.
  The app will treat it as a bug in the module.

A module must never swallow an exception and print a fake success.

---

## 7. Timeouts and cancellation

The app enforces `context.deadlineMs` by killing the module process. The module
must treat SIGTERM as "stop and exit promptly"; a module that traps SIGTERM and
keeps working will be SIGKILLed and its output discarded.

Because invocation is per-call, a killed call leaves no state behind. A module
requiring resumable long work must model it as multiple calls with explicit state
passed in `input`, never as a background process.

---

## 8. Versioning

- The contract has a version. Breaking changes bump the major.
- A module declares the contract version it implements. An app must refuse to run
  a module whose declared major differs from its own.
- A module's own `version` is independent and follows semver. Changing `output`
  in a way that breaks consumers is a major bump.
- Both `contract` versions are exchanged at runtime, so a mismatch is detected
  before work starts, not after.

---

## 9. What a module is not

- Not a library. The app does not import it, link it, or share memory with it.
- Not a service. There is no port, no health check, no connection pool.
- Not a plugin in the host-language sense. There is no host language.
- Not stateful. State lives in the app or in a store the app hands the module.

If a piece of logic needs to be called twice with shared in-memory state, it is
one module with two `op`s, not two modules.

---

## 10. Minimal possible module

A valid module, entire manifest aside, in Python:

```python
#!/usr/bin/env python3
import json, sys

req = json.load(sys.stdin)
print(json.dumps({
    "contract": "1.0",
    "callId": req["callId"],
    "status": "ok",
    "output": {"echoed": req["input"]},
}))
```

That is the whole idea. Everything else in this spec is what that script must do
when things go wrong.
