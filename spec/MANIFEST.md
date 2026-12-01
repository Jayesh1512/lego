# Module Manifest

Every module ships a file named `lego.json` at its root. The app reads it to know
how to run the module and what it is allowed to do. Nothing about a module is
known to an app except what is in this file plus the contract.

## Full example

```json
{
  "manifestVersion": "1",
  "id": "antseed.sourcer",
  "version": "0.3.1",
  "contract": "1.0",
  "title": "ICP Sourcer",
  "description": "Finds new companies matching an ICP profile. Floor of 10 per run.",
  "kind": "source",
  "command": ["python3", "src/main.py"],
  "ops": {
    "run": {
      "inputSchema": "./schemas/run.input.json",
      "outputSchema": "./schemas/run.output.json",
      "description": "Source new companies for an ICP."
    }
  },
  "kindConsumes": [],
  "kindProduces": ["company"],
  "effects": {
    "reads": ["network:https://api.exa.ai", "db:supabase"],
    "writes": ["db:supabase#companies"],
    "destructive": false
  },
  "nondeterministic": true,
  "limits": {
    "timeoutMs": 120000,
    "maxInputBytes": 1048576,
    "maxOutputBytes": 16777216
  },
  "author": "jayesh",
  "license": "MIT"
}
```

## Fields

### Identity

| Field | Type | Required | Notes |
|---|---|---|---|
| `manifestVersion` | string | yes | Format of this file. Currently `"1"`. |
| `id` | string | yes | Stable, unique, dotted namespace. `vendor.module`. Immutable — renaming is a breaking change for every app wiring it. |
| `version` | string | yes | Semver of the module itself. |
| `contract` | string | yes | Contract version implemented. Must share a major with the app. |
| `title` | string | yes | Human name for UI. |
| `description` | string | no | One or two sentences. Written for a person choosing a module. |

### Execution

| Field | Type | Required | Notes |
|---|---|---|---|
| `command` | string[] | yes | Argv array. **Never a shell string** — no `sh -c`, no globs, no pipes. Resolved relative to the manifest's directory. |
| `cwd` | string | no | Working directory, relative to the manifest's directory. Defaults to the manifest's directory. |
| `ops` | object | yes | At minimum a `"run"` key. See below. |

`command` must not contain shell metacharacters. The app spawns it directly with
`argv` semantics. This is deliberate: it removes an entire class of injection
problems and makes the module runnable on any OS without a shell.

### Build

A compiled module cannot run from a fresh clone until it is built. `build` declares
how, so an app (or a human) knows what `install` means for this module:

```json
"build": {
  "command": ["npm", "install"],
  "then": ["npm", "run", "build"],
  "produces": "dist/"
}
```

| Field | Required | Notes |
|---|---|---|
| `command` | yes | Argv to install dependencies. |
| `then` | no | Argv to compile, run after `command`. |
| `produces` | no | Path created by the build. `command` should point into it. |

Omit `build` entirely for an interpreted module (Python, plain Node): such a module
runs directly from a clone, which is what makes it the cheaper default. A module
that declares `build` must also declare `fs:` writes for the paths it creates, since
building writes to disk.

### Ops

```json
"ops": {
  "run": {
    "inputSchema": "./schemas/run.input.json",
    "outputSchema": "./schemas/run.output.json",
    "description": "…",
    "idempotent": false
  }
}
```

| Field | Required | Notes |
|---|---|---|
| `inputSchema` | yes | Path to a JSON Schema (draft 2020-12 or draft-07). Validates `input`. |
| `outputSchema` | yes | Path to a JSON Schema. Validates `output` when `status` is `ok`. |
| `description` | no | Shown in UI. |
| `idempotent` | no | Default `false`. `true` means calling twice with identical input causes no additional side effect. The app may retry `idempotent: true` ops freely, and only within `retryable` for others. |

Schemas are JSON Schema files, not code. Any language can validate against them
and any app can generate a UI from them without knowing the module.

### Wiring

`kindProduces` / `kindConsumes` are lists of **data kind tokens** — nouns like
`company`, `contact`, `dossier`, `score`, `draft`. They are the plugs on the brick.

- `kindProduces` — what this module emits in `output`.
- `kindConsumes` — what it needs in `input`.

An app wires modules by matching a producer's token to a consumer's token. Two
modules agreeing on the token name is the whole compatibility check at the wiring
level; the schema check happens at call time.

The token vocabulary is **not** defined by this framework. Each app defines its own
vocabulary in its own repo. This spec only requires that tokens are lowercase
single words or `snake_case`, with no version suffix (version is in the schema).

`kind` is a single coarse label for grouping in UI:

`source`, `extractor`, `resolver`, `researcher`, `people`, `criterion`,
`aggregator`, `finder`, `writer`, `checker`, `exporter`, `shell`, `other`.

It is cosmetic. Wiring uses tokens, not `kind`.

### Effects

See CONTRACT.md §4. `effects` is enforced, not decorative.

### Determinism

`nondeterministic: true` opts the module out of replay and caching. Omit it
(or set `false`) when the module is pure.

### Limits

| Field | Default | Notes |
|---|---|---|
| `timeoutMs` | 30000 | The module's own requested budget. The app may impose a lower one. |
| `maxInputBytes` | 1048576 | The module refuses larger input with exit `2`. |
| `maxOutputBytes` | 16777216 | The app refuses to buffer more than this. |

## Validation rules

A manifest is invalid if any of these hold. The conformance validator checks all of them.

1. Not valid JSON.
2. `manifestVersion` is not `"1"`.
3. `id` does not match `^[a-z0-9][a-z0-9_-]*(\.[a-z0-9][a-z0-9_-]*)+$`.
4. `version` is not semver.
5. `ops` has no `"run"` key.
6. Any op's `inputSchema`/`outputSchema` path does not exist on disk or is not
   valid JSON Schema.
7. `command` is empty, or its first element contains `/` and does not resolve.
8. `kindProduces` and `kindConsumes` share a token (a module that consumes what it
   produces is a legal but suspicious cycle — the validator warns, does not fail).
9. Any token does not match `^[a-z][a-z0-9_]*$`.
10. `nondeterministic` is absent but the module fails the determinism check in the
    validator (running it twice yields different output).

## File layout of a module

```
my-module/
  lego.json
  schemas/
    run.input.json
    run.output.json
  src/
    main.py
```

Only `lego.json` is mandatory, plus the schema files it references. Everything
else is the module author's business.
