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
3. **Schema filenames are `<op>.<direction>.json`**, where direction is `input` or
   `output`. An op named `score` has `score.input.json` and `score.output.json`.
4. **Generated output is never committed.** `dist/`, `node_modules/`, `__pycache__/`,
   `*.pyc`. If a build artefact is needed to run, it is produced by `build`.
5. **A module does not read files above its own directory.** Everything it needs is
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
range fails the same way. See §8.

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

## 7. Changing these conventions

1. Propose the change in `spec/CONVENTIONS.md` **and** its enforcement, in one commit.
2. If a rule cannot be enforced, say so in §8 with the reason and what to look for in
   review. Do not leave a rule silently unenforced.
3. A convention change that invalidates existing modules is a framework **major** and
   must include a migration note in `README.md`.

---

## 8. Enforcement map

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
| test counts and doc paths | `Documentation` test class |
| stdlib-only tools | review + `tools/` importing nothing |
| no committed `dist/` | `.gitignore` + review |
| directory naming | review |

**Enforced by review, deliberately** (and why): directory naming and "no committed
build output" are trivial to see in a diff and awkward to check without walking the
whole tree on every run. If either starts slipping, promote it to a check.
