#!/usr/bin/env python3
"""Enforcement for spec/CONVENTIONS.md.

A convention that nothing checks is a convention that lasts until the next busy
week. These tests are the enforcement, and they are written in the same negative
style as the rest of the suite: most of them prove something is *rejected*.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import lego_conform  # noqa: E402


def conform(module_path: str) -> dict:
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "tools", "lego_conform.py"),
         module_path, "--json"],
        capture_output=True, text=True, timeout=180,
    )
    if not proc.stdout.strip():
        raise AssertionError(f"validator produced no output: {proc.stderr[:400]}")
    return json.loads(proc.stdout)


def failed_checks(report: dict) -> set:
    return {c["check"] for c in report["failures"]}


class ExactVersionRule(unittest.TestCase):
    """spec/CONVENTIONS.md section 6."""

    def test_accepts_exact_versions(self):
        for spec in ("1.2.3", "12.6.3", "1.2.3-beta.1", "2024.11.0", "1.2.3+build.7"):
            self.assertTrue(lego_conform.is_exact_version(spec), f"{spec} should be exact")

    def test_rejects_every_floating_form(self):
        for spec in ("^1.2.3", "~1.2.3", ">=1.2.3", "<2", "1.x", "1.2.*", "*",
                     "latest", "next", "workspace:*", "file:../x",
                     "git+https://example.com/x.git", "https://example.com/x.tgz",
                     "1.2", "1", ""):
            self.assertFalse(lego_conform.is_exact_version(spec),
                             f"{spec!r} must not be accepted as exact")


class CommittedPackages(unittest.TestCase):
    """Every package.json that ships in this repo must obey the pinning rules."""

    def _package_jsons(self):
        found = []
        for base in ("templates", "examples", "tests/fixtures"):
            for dirpath, dirnames, filenames in os.walk(os.path.join(ROOT, base)):
                dirnames[:] = [d for d in dirnames if d not in ("node_modules", "dist")]
                if "package.json" in filenames:
                    found.append(dirpath)
        return found

    def test_every_committed_package_json_is_fully_pinned(self):
        offenders = []
        for d in self._package_jsons():
            with open(os.path.join(d, "package.json")) as f:
                pkg = json.load(f)
            for field in ("dependencies", "devDependencies",
                          "optionalDependencies", "peerDependencies"):
                for name, spec in (pkg.get(field) or {}).items():
                    if not lego_conform.is_exact_version(spec):
                        offenders.append(f"{os.path.relpath(d, ROOT)}: {name}={spec!r}")
        # The unpinned fixture exists precisely to be rejected.
        offenders = [o for o in offenders if "unpinned-module" not in o]
        self.assertEqual(offenders, [], "non-exact versions outside the fixture")

    def test_every_committed_package_json_has_a_lockfile(self):
        missing = []
        for d in self._package_jsons():
            if "unpinned-module" in d:
                continue
            if not any(os.path.isfile(os.path.join(d, n))
                       for n in lego_conform.LOCKFILE_NAMES):
                missing.append(os.path.relpath(d, ROOT))
        self.assertEqual(missing, [], "modules shipping package.json need a lockfile")

    def test_every_shipped_npmrc_pins_save_exact(self):
        for d in self._package_jsons():
            if "unpinned-module" in d:
                continue
            settings = lego_conform.read_npmrc(d)
            for required in lego_conform.REQUIRED_NPMRC:
                key, value = required.split("=")
                self.assertEqual(settings.get(key), value,
                                 f"{os.path.relpath(d, ROOT)}/.npmrc missing {required}")

    def test_nest_template_build_uses_npm_ci(self):
        with open(os.path.join(ROOT, "templates/nest/lego.json")) as f:
            manifest = json.load(f)
        self.assertIn("ci", manifest["build"]["command"],
                      "npm install rewrites the lockfile; npm ci refuses to run "
                      "when it disagrees with package.json")
        self.assertNotIn("install", manifest["build"]["command"])


class RejectionThroughTheValidator(unittest.TestCase):
    """Each rule, proven through the validator rather than asserted in isolation."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="lego-conv-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _scaffold(self, name="m"):
        dest = os.path.join(self.tmp, name)
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "lego_new.py"), dest,
             "--id", "t.conv", "--title", "Conv", "--lang", "node", "--no-check"],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return dest

    def _add_package_json(self, dest, deps=None, npmrc=True, lockfile=True):
        with open(os.path.join(dest, "package.json"), "w") as f:
            json.dump({"name": "t-conv", "version": "1.0.0", "private": True,
                       "dependencies": deps or {}}, f)
        if lockfile:
            with open(os.path.join(dest, "package-lock.json"), "w") as f:
                json.dump({"name": "t-conv", "version": "1.0.0",
                           "lockfileVersion": 3, "packages": {}}, f)
        if npmrc:
            with open(os.path.join(dest, ".npmrc"), "w") as f:
                f.write("save-exact=true\npackage-lock=true\nengine-strict=true\n")

    def test_unpinned_fixture_is_rejected_for_exactly_one_reason(self):
        report = conform(os.path.join(ROOT, "tests/fixtures/unpinned-module"))
        self.assertFalse(report["conforms"])
        self.assertEqual(failed_checks(report),
                         {"package: every dependency is pinned exactly"},
                         "a fixture must fail for exactly one reason")

    def test_missing_lockfile_is_rejected(self):
        dest = self._scaffold("nolock")
        self._add_package_json(dest, deps={"rxjs": "7.8.2"}, lockfile=False)
        self.assertIn("package: lockfile is present", failed_checks(conform(dest)))

    def test_missing_npmrc_is_rejected(self):
        dest = self._scaffold("nonpmrc")
        self._add_package_json(dest, deps={"rxjs": "7.8.2"}, npmrc=False)
        self.assertIn("package: .npmrc sets save-exact=true",
                      failed_checks(conform(dest)))

    def test_npm_install_build_is_rejected(self):
        dest = self._scaffold("npminstall")
        self._add_package_json(dest, deps={"rxjs": "7.8.2"})
        with open(os.path.join(dest, "lego.json")) as f:
            manifest = json.load(f)
        manifest["build"] = {"command": ["npm", "install"], "produces": "dist/"}
        manifest["effects"]["writes"] = ["fs:dist/**"]
        with open(os.path.join(dest, "lego.json"), "w") as f:
            json.dump(manifest, f)
        self.assertIn("package: build uses npm ci, not npm install",
                      failed_checks(conform(dest)))

    def test_build_output_must_be_declared_in_effects(self):
        dest = self._scaffold("effectless")
        self._add_package_json(dest, deps={"rxjs": "7.8.2"})
        with open(os.path.join(dest, "lego.json")) as f:
            manifest = json.load(f)
        manifest["build"] = {"command": ["npm", "ci"], "produces": "dist/"}
        manifest["effects"]["writes"] = []
        with open(os.path.join(dest, "lego.json"), "w") as f:
            json.dump(manifest, f)
        self.assertIn("package: build output is declared in effects.writes",
                      failed_checks(conform(dest)))

    def test_misnamed_schema_is_rejected(self):
        """spec/CONVENTIONS.md section 1.2: <op>.<direction>.json."""
        dest = self._scaffold("schemas")
        os.rename(os.path.join(dest, "schemas/run.input.json"),
                  os.path.join(dest, "schemas/input.json"))
        with open(os.path.join(dest, "lego.json")) as f:
            manifest = json.load(f)
        manifest["ops"]["run"]["inputSchema"] = "./schemas/input.json"
        with open(os.path.join(dest, "lego.json"), "w") as f:
            json.dump(manifest, f)
        self.assertIn("layout: schema filenames follow <op>.<direction>.json",
                      failed_checks(conform(dest)))

    def test_python_module_is_not_failed_for_having_no_package_json(self):
        """The pinning rules must not leak onto a module that ships no packages."""
        dest = os.path.join(self.tmp, "py")
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "lego_new.py"), dest,
             "--id", "t.py", "--title", "Py", "--lang", "python", "--no-check"],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = conform(dest)
        self.assertTrue(report["conforms"], report["failures"])
        self.assertFalse([c for c in report["checks"] if c["check"].startswith("package:")],
                         "package checks must be skipped entirely without package.json")


class Logging(unittest.TestCase):
    """spec/CONVENTIONS.md section 8, and AGENTS.md section 3."""

    REQUIRED = ("ts", "level", "msg", "module", "callId")

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="lego-log-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _scaffold(self, lang, name):
        dest = os.path.join(self.tmp, name)
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "lego_new.py"), dest,
             "--id", f"t.{name}", "--title", "Log", "--lang", lang, "--no-check"],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return dest

    def _invoke(self, dest, lang, module_id):
        entry = {"python": ["python3", "src/main.py"],
                 "node": ["node", "src/main.js"]}[lang]
        return subprocess.run(
            entry,
            input=json.dumps({
                "contract": "1.0", "callId": "log1", "moduleId": module_id,
                "op": "run", "input": {},
                "context": {"env": {"LEGO_LOG_LEVEL": "info"}},
            }),
            capture_output=True, text=True, cwd=dest, timeout=60,
        )

    def _assert_standard(self, proc, module_id):
        # stdout carries the envelope and nothing else
        self.assertEqual(len(proc.stdout.strip().splitlines()), 1,
                         "stdout must be exactly one JSON object")
        self.assertEqual(json.loads(proc.stdout)["status"], "ok")

        lines = [ln for ln in proc.stderr.strip().splitlines() if ln.strip()]
        self.assertTrue(lines, "the template should log at level info")
        for line in lines:
            record = json.loads(line)          # raises if it is not JSON Lines
            for field in self.REQUIRED:
                self.assertIn(field, record, f"log record missing {field}: {record}")
            self.assertIn(record["level"], ("debug", "info", "warn", "error"))
            self.assertEqual(record["module"], module_id)
            self.assertNotIn(" ", record["msg"][:1] + record["msg"][-1:],
                             "msg should be a plain sentence")

    def test_python_template_logs_json_lines_to_stderr(self):
        dest = self._scaffold("python", "py")
        self._assert_standard(self._invoke(dest, "python", "t.py"), "t.py")

    def test_node_template_logs_json_lines_to_stderr(self):
        dest = self._scaffold("node", "js")
        self._assert_standard(self._invoke(dest, "node", "t.js"), "t.js")

    def test_level_from_context_env_honoured(self):
        """debug lines appear only when context.env asks for them."""
        dest = self._scaffold("python", "lvl")
        quiet = self._invoke(dest, "python", "t.lvl")
        loud = subprocess.run(
            ["python3", "src/main.py"],
            input=json.dumps({"contract": "1.0", "callId": "l2", "moduleId": "t.lvl",
                              "op": "run", "input": {},
                              "context": {"env": {"LEGO_LOG_LEVEL": "error"}}}),
            capture_output=True, text=True, cwd=dest, timeout=60,
        )
        self.assertIn("info", quiet.stderr)
        self.assertEqual(loud.stderr.strip(), "",
                         "LEGO_LOG_LEVEL=error must silence info records")

    def test_prose_on_stderr_warns_but_does_not_fail(self):
        """Runtimes emit their own chatter; that must not break conformance."""
        dest = self._scaffold("python", "prose")
        main_path = os.path.join(dest, "src/main.py")
        with open(main_path) as f:
            src = f.read()
        # Write prose to stderr the way a careless module would. Built as separate
        # lines so no nested escape sequences are involved.
        prose = ["from service import TaskService", "import sys as _s",
                 "_s.stderr.write('just some prose')"]
        src = src.replace("from service import TaskService", "\n".join(prose))
        with open(main_path, "w") as f:
            f.write(src)
        report = conform(dest)
        self.assertTrue(report["conforms"],
                        "a prose line on stderr must be a warning, not a failure")
        warned = {c["check"] for c in report["warnings"]}
        self.assertIn("logging: stderr is structured JSON lines", warned)

    def test_agents_md_states_the_logging_rules(self):
        with open(os.path.join(ROOT, "AGENTS.md")) as f:
            text = f.read()
        self.assertIn("Rules for logging", text)
        for rule in ("stderr", "JSON Lines", "callId", "LEGO_LOG_LEVEL",
                     "logger: false", "redact"):
            self.assertIn(rule, text, f"AGENTS.md logging rules must mention {rule}")


class LogPresenter(unittest.TestCase):
    """tools/lego_log.py: colour is presentation, not transport (CONVENTIONS 8.7)."""

    RECORDS = [
        {"ts": "2026-12-01T09:14:02.113Z", "level": "debug", "msg": "cache hit",
         "module": "acme.x", "callId": "c1"},
        {"ts": "2026-12-01T09:14:02.200Z", "level": "info", "msg": "fetched rows",
         "module": "acme.x", "callId": "c1", "count": 42},
        {"ts": "2026-12-01T09:14:02.300Z", "level": "warn", "msg": "page 3 timed out",
         "module": "acme.x", "callId": "c1"},
        {"ts": "2026-12-01T09:14:02.400Z", "level": "error", "msg": "upstream returned 503",
         "module": "acme.x", "callId": "c1", "retryable": True},
    ]
    TOOL = os.path.join(ROOT, "tools", "lego_log.py")

    def _render(self, args, env=None, extra_lines=()):
        payload = "\n".join(json.dumps(r) for r in self.RECORDS)
        if extra_lines:
            payload += "\n" + "\n".join(extra_lines)
        base = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")}
        if env:
            base.update(env)
        return subprocess.run([sys.executable, self.TOOL] + args,
                              input=payload, capture_output=True, text=True,
                              env=base, timeout=30)

    def test_plain_output_has_no_escapes(self):
        proc = self._render(["--color=never"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("\x1b", proc.stdout)

    def test_every_level_is_rendered_with_a_label(self):
        proc = self._render(["--color=never"])
        for label in ("DEBUG", "INFO", "WARN", "ERROR"):
            self.assertIn(label, proc.stdout)
        self.assertIn("fetched rows", proc.stdout)
        self.assertIn("count=42", proc.stdout)

    def test_always_emits_ansi(self):
        proc = self._render(["--color=always"])
        self.assertIn("\x1b[", proc.stdout)
        self.assertIn("\x1b[1;31m", proc.stdout, "errors should be bold red")
        self.assertIn("\x1b[33m", proc.stdout, "warnings should be yellow")

    def test_no_color_env_wins_over_tty_detection(self):
        proc = self._render(["--color=auto"], env={"NO_COLOR": ""})
        self.assertNotIn("\x1b", proc.stdout, "NO_COLOR present (even empty) disables")

    def test_term_dumb_disables_colour(self):
        proc = self._render(["--color=auto"], env={"TERM": "dumb"})
        self.assertNotIn("\x1b", proc.stdout)

    def test_force_color_overrides(self):
        proc = self._render(["--color=auto"], env={"FORCE_COLOR": "1"})
        self.assertIn("\x1b[", proc.stdout)

    def test_runtime_chatter_passes_through_unchanged(self):
        proc = self._render(["--color=never"],
                            extra_lines=("some runtime warning", "another line"))
        self.assertIn("some runtime warning", proc.stdout)
        self.assertIn("another line", proc.stdout)

    def test_a_module_emitting_ansi_is_warned(self):
        """The module must not colourize its own records; the presenter does."""
        import tempfile, shutil
        tmp = tempfile.mkdtemp(prefix="lego-ansi-")
        try:
            dest = os.path.join(tmp, "mod")
            subprocess.run([sys.executable, os.path.join(ROOT, "tools", "lego_new.py"),
                            dest, "--id", "t.ansi", "--title", "Ansi",
                            "--lang", "python", "--no-check"],
                           capture_output=True, text=True, timeout=60)
            main_path = os.path.join(dest, "src/main.py")
            with open(main_path) as f:
                src = f.read()
            esc = chr(27)
            injected = "\n".join([
                "from service import TaskService",
                "import sys as _s",
                f"_s.stderr.write('{esc}[31mcoloured{esc}[0m')",
            ])
            src = src.replace("from service import TaskService", injected)
            with open(main_path, "w") as f:
                f.write(src)

            report = conform(dest)
            self.assertTrue(report["conforms"],
                            "ANSI on stderr is a warning, not a contract failure")
            self.assertIn("logging: stderr carries no ANSI escapes",
                          {c["check"] for c in report["warnings"]})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class Inventory(unittest.TestCase):
    """tools/lego_inspect.py: how you find out what a module can do."""

    TOOL = os.path.join(ROOT, "tools", "lego_inspect.py")

    def tearDown(self):
        shutil.rmtree(getattr(self, "tmp", ""), ignore_errors=True)

    def _run(self, args):
        return subprocess.run([sys.executable, self.TOOL] + args,
                              capture_output=True, text=True, timeout=180)

    def test_describes_a_modules_capabilities(self):
        proc = self._run([os.path.join(ROOT, "examples/textstats-module"), "--json"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        entry = json.loads(proc.stdout)[0]
        self.assertEqual(entry["id"], "acme.textstats")
        ops = {c["op"] for c in entry["capabilities"]}
        self.assertEqual(ops, {"run"})
        run = entry["capabilities"][0]
        self.assertIn("text", run["input_summary"])
        self.assertIn("words", run["output_summary"])
        self.assertEqual(entry["consumes"], ["text"])
        self.assertEqual(entry["produces"], ["text_stats"])

    def test_capabilities_show_fields_not_file_paths(self):
        """The human view answers 'what does it do'; schema paths are noise there."""
        proc = self._run([os.path.join(ROOT, "examples/textstats-module")])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("what this module can do", proc.stdout)
        self.assertIn("takes", proc.stdout)
        self.assertIn("gives", proc.stdout)
        self.assertIn("required", proc.stdout)
        self.assertNotIn("schemas/", proc.stdout,
                         "file paths do not tell a reader what the module does")

    def test_json_carries_structured_fields_for_each_op(self):
        proc = self._run([os.path.join(ROOT, "examples/textstats-module"), "--json"])
        capability = json.loads(proc.stdout)[0]["capabilities"][0]
        self.assertEqual(capability["input_fields"],
                         [{"name": "text", "type": "string", "required": True}])
        names = {f["name"] for f in capability["output_fields"]}
        self.assertEqual(names, {"words", "lines", "chars"})

    def test_optional_fields_are_marked_and_required_ones_come_first(self):
        self.tmp = tempfile.mkdtemp(prefix="lego-cap-")
        dest = os.path.join(self.tmp, "opt")
        os.makedirs(os.path.join(dest, "schemas"))
        os.makedirs(os.path.join(dest, "src"))
        with open(os.path.join(dest, "lego.json"), "w") as f:
            json.dump({
                "manifestVersion": "1", "id": "t.opt", "version": "1.0.0",
                "contract": "1.0", "title": "Opt", "kind": "other",
                "command": ["python3", "src/main.py"],
                "ops": {"run": {"inputSchema": "./schemas/run.input.json",
                                "outputSchema": "./schemas/run.output.json",
                                "description": "Does the thing."}},
                "effects": {"reads": [], "writes": [], "destructive": False},
            }, f)
        with open(os.path.join(dest, "schemas/run.input.json"), "w") as f:
            json.dump({"type": "object", "required": ["alpha"],
                       "properties": {"zeta": {"type": "string"},
                                      "alpha": {"type": "string"}}}, f)
        with open(os.path.join(dest, "schemas/run.output.json"), "w") as f:
            json.dump({"type": "object", "properties": {}}, f)
        with open(os.path.join(dest, "src/main.py"), "w") as f:
            f.write("import sys\nsys.stdin.read()\n")

        entry = json.loads(self._run([dest, "--json"]).stdout)[0]
        fields = entry["capabilities"][0]["input_fields"]
        self.assertEqual([f["name"] for f in fields], ["alpha", "zeta"],
                         "required fields should be listed before optional ones")
        self.assertEqual([f["required"] for f in fields], [True, False])

        human = self._run([dest]).stdout
        self.assertIn("optional", human)
        self.assertIn("1 required", human)

    def test_capabilities_flag_prints_only_the_capabilities(self):
        proc = self._run([os.path.join(ROOT, "examples"), "--capabilities"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("run", proc.stdout)
        for omitted in ("EFFECTS", "RUNTIME", "WIRING", "MODULE"):
            self.assertNotIn(omitted, proc.stdout,
                             "--capabilities must not print the summary table")

    def test_json_is_the_shape_a_composer_needs(self):
        proc = self._run([os.path.join(ROOT, "examples"), "--json"])
        entries = json.loads(proc.stdout)
        self.assertEqual(len(entries), 3)
        for entry in entries:
            for key in ("id", "version", "contract", "capabilities",
                        "consumes", "produces", "effects", "command"):
                self.assertIn(key, entry, f"composer needs {key}")

    def test_workspace_scan_finds_every_fixture(self):
        proc = self._run([os.path.join(ROOT, "tests/fixtures"), "--json"])
        ids = {e.get("id") for e in json.loads(proc.stdout)}
        for expected in ("lego.unpinned", "lego.liar", "lego.crasher"):
            self.assertIn(expected, ids)

    def test_scan_skips_dependency_directories(self):
        """node_modules and dist hold copies; listing them would be noise."""
        proc = self._run([os.path.join(ROOT, "templates"), "--brief"])
        self.assertNotIn("node_modules", proc.stdout)
        self.assertNotIn("dist/lego.json", proc.stdout)

    def test_an_invalid_module_is_reported_not_crashed(self):
        self.tmp = tempfile.mkdtemp(prefix="lego-inv-")
        bad = os.path.join(self.tmp, "bad")
        os.makedirs(bad)
        with open(os.path.join(bad, "lego.json"), "w") as f:
            f.write("{not json")
        proc = self._run([bad, "--json"])
        self.assertEqual(proc.returncode, 0, "one bad module must not abort the listing")
        entry = json.loads(proc.stdout)[0]
        self.assertFalse(entry["ok"])
        self.assertIn("error", entry)

    def test_no_modules_found_exits_2(self):
        self.tmp = tempfile.mkdtemp(prefix="lego-inv-")
        proc = self._run([self.tmp])
        self.assertEqual(proc.returncode, 2)

    def test_inspect_does_not_execute_the_module(self):
        """A pure read of lego.json. Only --check may run anything."""
        self.tmp = tempfile.mkdtemp(prefix="lego-inv-")
        dest = os.path.join(self.tmp, "side-effect")
        subprocess.run([sys.executable, os.path.join(ROOT, "tools", "lego_new.py"),
                        dest, "--id", "t.side", "--title", "T", "--lang", "python",
                        "--no-check"], capture_output=True, timeout=60)

        # The stub writes next to itself, i.e. src/EXECUTED.
        marker = os.path.join(dest, "src", "EXECUTED")
        with open(os.path.join(dest, "src/main.py"), "w") as f:
            f.write("import pathlib, sys\n"
                    "pathlib.Path(__file__).with_name('EXECUTED').write_text('yes')\n"
                    "sys.stdin.read()\n")

        self._run([dest])
        self.assertFalse(os.path.exists(marker),
                         "lego_inspect must not run a module without --check")

        self._run([dest, "--check"])
        self.assertTrue(os.path.exists(marker),
                        "--check is the flag that runs conformance")

    def test_unrendered_templates_are_labelled_not_listed_as_modules(self):
        """A template has {{PLACEHOLDERS}}; it is not a module until scaffolded."""
        proc = self._run([os.path.join(ROOT, "templates"), "--json"])
        entries = json.loads(proc.stdout)
        self.assertEqual(len(entries), 3)
        for entry in entries:
            self.assertTrue(entry.get("template"),
                            f"{entry['id']} is not scaffolded and must be marked")
        brief = self._run([os.path.join(ROOT, "templates"), "--brief"])
        self.assertIn("(template)", brief.stdout)
        self.assertNotIn("{{ID}}", brief.stdout)

    def test_bad_op_name_is_rejected(self):
        self.tmp = tempfile.mkdtemp(prefix="lego-inv-")
        dest = os.path.join(self.tmp, "badop")
        subprocess.run([sys.executable, os.path.join(ROOT, "tools", "lego_new.py"),
                        dest, "--id", "t.badop", "--title", "T", "--lang", "python",
                        "--no-check"], capture_output=True, timeout=60)
        manifest_path = os.path.join(dest, "lego.json")
        with open(manifest_path) as f:
            manifest = json.load(f)
        manifest["ops"]["RunIt"] = dict(manifest["ops"]["run"])
        with open(manifest_path, "w") as f:
            json.dump(manifest, f)

        failed = failed_checks(conform(dest))
        self.assertIn("manifest: op names are lowercase snake_case", failed)


class TypeSafety(unittest.TestCase):
    """spec/CONVENTIONS.md section 9: schemas are the only description of the data."""

    TOOL = os.path.join(ROOT, "tools", "lego_types.py")

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="lego-types-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _scaffold(self, name, lang):
        dest = os.path.join(self.tmp, name)
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "lego_new.py"), dest,
             "--id", f"t.{name}", "--title", "T", "--lang", lang, "--no-check"],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return dest

    def _run(self, dest, lang, module_id, payload):
        entry = {"python": ["python3", "src/main.py"],
                 "node": ["node", "src/main.js"]}[lang]
        return subprocess.run(
            entry,
            input=json.dumps({"contract": "1.0", "callId": "c1",
                              "moduleId": module_id, "op": "run", "input": payload}),
            capture_output=True, text=True, cwd=dest, timeout=60,
        )

    def test_every_template_ships_generated_types(self):
        for lang, name in (("python", "wire.py"), ("node", "wire.js"), ("nest", "wire.ts")):
            path = os.path.join(ROOT, "templates", lang, "src", name)
            self.assertTrue(os.path.isfile(path), f"templates/{lang} has no {name}")
            with open(path) as f:
                self.assertIn("GENERATED by tools/lego_types.py", f.read())

    def test_generator_is_deterministic(self):
        dest = self._scaffold("det", "python")
        target = os.path.join(dest, "src/wire.py")
        with open(target) as f:
            first = f.read()
        subprocess.run([sys.executable, self.TOOL, dest], capture_output=True, timeout=60)
        with open(target) as f:
            self.assertEqual(first, f.read(), "two runs must produce identical bytes")

    def test_scaffold_is_typed(self):
        for lang in ("python", "node"):
            dest = self._scaffold(f"typed{lang}", lang)
            name = "wire.py" if lang == "python" else "wire.js"
            self.assertTrue(os.path.isfile(os.path.join(dest, "src", name)),
                            "lego_new must generate the typed surface")
            self.assertTrue(conform(dest)["conforms"])

    def test_stale_types_are_rejected(self):
        dest = self._scaffold("stale", "python")
        schema_path = os.path.join(dest, "schemas/run.input.json")
        with open(schema_path) as f:
            schema = json.load(f)
        schema["properties"] = {"text": {"type": "string"}}   # schema moves on...
        with open(schema_path, "w") as f:
            json.dump(schema, f)                             # ...wire.py does not
        failed = failed_checks(conform(dest))
        self.assertIn("types: generated types match the schemas", failed)

    def test_bad_input_is_rejected_with_problem_paths(self):
        """A wrong shape must fail as data, not as a KeyError or an undefined."""
        for lang in ("python", "node"):
            dest = self._scaffold(f"bad{lang}", lang)
            module_id = f"t.bad{lang}"
            proc = self._run(dest, lang, module_id, {"oops": 1})
            self.assertEqual(proc.returncode, 2, proc.stderr)
            envelope = json.loads(proc.stdout)
            self.assertEqual(envelope["status"], "error")
            self.assertEqual(envelope["error"]["code"], "BAD_INPUT")
            problems = envelope["error"]["details"]["problems"]
            self.assertTrue(any("oops" in p for p in problems), problems)

    def test_off_schema_output_is_internal_not_fake_success(self):
        """Returning a valid-looking envelope over bad output would hide the bug."""
        dest = self._scaffold("badout", "python")
        service_path = os.path.join(dest, "src/service.py")
        with open(service_path) as f:
            src = f.read()
        src = src.replace('output: RunOutput = {"ok": True}',
                          'output = {"nope": True}  # deliberately off-schema')
        with open(service_path, "w") as f:
            f.write(src)

        proc = self._run(dest, "python", "t.badout", {})
        self.assertEqual(proc.returncode, 1, proc.stderr)
        envelope = json.loads(proc.stdout)
        self.assertEqual(envelope["status"], "error")
        self.assertEqual(envelope["error"]["code"], "INTERNAL")

    def test_unsupported_schema_keyword_is_reported(self):
        dest = self._scaffold("unsup", "python")
        schema_path = os.path.join(dest, "schemas/run.input.json")
        with open(schema_path) as f:
            schema = json.load(f)
        schema["pattern"] = "^[a-z]+$"          # not in the supported subset
        with open(schema_path, "w") as f:
            json.dump(schema, f)
        proc = subprocess.run([sys.executable, self.TOOL, dest],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("unsupported schema keywords", proc.stderr)
        self.assertIn("pattern", proc.stderr)

    def test_generated_file_does_not_shadow_the_stdlib(self):
        """src/ is sys.path[0]; a types.py there would shadow the stdlib module."""
        for lang, name in (("python", "wire.py"), ("node", "wire.js"), ("nest", "wire.ts")):
            self.assertFalse(
                os.path.isfile(os.path.join(ROOT, "templates", lang, "src", "types.py")),
                f"templates/{lang} must not contain types.py")


if __name__ == "__main__":
    unittest.main(verbosity=2)
