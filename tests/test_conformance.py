#!/usr/bin/env python3
"""Self-verifying suite for the Lego contract and its validator.

The point of these tests is NOT that the validator prints PASS. It is that the
validator rejects modules that violate the contract, and accepts ones that do.
A validator that accepts everything passes every happy-path test, so the negative
cases here carry the real weight.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, "tools", "lego_conform.py")


def conform(module_rel: str, *flags: str) -> dict:
    """Run the validator and return its parsed JSON report."""
    proc = subprocess.run(
        [sys.executable, TOOL, os.path.join(ROOT, module_rel), "--json", *flags],
        capture_output=True, text=True, timeout=180,
    )
    if not proc.stdout.strip():
        raise AssertionError(f"validator produced no output: {proc.stderr[:500]}")
    return json.loads(proc.stdout)


class ConformingModules(unittest.TestCase):
    def test_echo_module_conforms(self):
        r = conform("examples/echo-module", "--examples")
        self.assertTrue(r["conforms"], f"unexpected failures: {r['failures']}")
        self.assertEqual(r["failures"], [])

    def test_uppercase_module_conforms(self):
        """Proves the contract is not tied to one implementation language."""
        r = conform("examples/uppercase-module", "--examples")
        self.assertTrue(r["conforms"], f"unexpected failures: {r['failures']}")

    def test_uppercase_module_actually_uppercases(self):
        """Conformance is not correctness — this checks the module does its job."""
        with open(os.path.join(ROOT, "examples/uppercase-module/lego.json")) as f:
            manifest = json.load(f)
        proc = subprocess.run(
            manifest["command"],
            input=json.dumps({
                "contract": "1.0", "callId": "t1", "moduleId": "lego.uppercase",
                "op": "run", "input": {"text": "lego"},
            }),
            capture_output=True, text=True,
            cwd=os.path.join(ROOT, "examples/uppercase-module"), timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["output"]["text"], "LEGO")


class ViolatingModules(unittest.TestCase):
    def test_broken_manifest_is_rejected(self):
        r = conform("tests/fixtures/broken-module")
        self.assertFalse(r["conforms"])
        failed = {c["check"] for c in r["failures"]}
        # Every one of these is a deliberate defect in the fixture.
        expected = {
            "manifest: id matches dotted namespace",
            "manifest: version is semver",
            "manifest: contract major is 1",
            "manifest: kind is a known label",
            "manifest: command is a non-empty argv array",
            "manifest: ops contains 'run'",
            "manifest: effects declares reads, writes, destructive",
        }
        missing = expected - failed
        self.assertFalse(missing, f"validator failed to catch: {sorted(missing)}")

    def test_nondeterminism_without_declaration_is_rejected(self):
        r = conform("tests/fixtures/liar-module")
        self.assertFalse(r["conforms"])
        failed = {c["check"] for c in r["failures"]}
        self.assertIn("runtime: deterministic (two identical calls agree)", failed)

    def test_single_chunk_stdin_reader_is_rejected(self):
        """A module that reads one stdin chunk passes on small input and fails
        on anything past the 64 KiB pipe buffer. Only a large-input probe finds it."""
        r = conform("tests/fixtures/chunking-module")
        self.assertFalse(r["conforms"])
        failed = {c["check"] for c in r["failures"]}
        self.assertIn("runtime: survives input larger than the pipe buffer", failed)

    def test_padding_preserves_json_validity(self):
        """The large-input probe must not itself be malformed JSON."""
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import importlib
        mod = importlib.import_module("lego_conform")
        body = json.dumps({"a": 1})
        filler = 100000 - len(body)
        padded = "{" + (" " * filler) + body[1:]
        self.assertEqual(json.loads(padded), {"a": 1})
        self.assertGreater(len(padded), 65536)

    def test_crash_is_not_reported_as_a_handled_error(self):
        """Regression: an uncaught exception exits 1, the same code a handled
        error uses. The validator must classify on the envelope, not the code."""
        r = conform("tests/fixtures/crash-module")
        self.assertFalse(r["conforms"])
        failed = {c["check"] for c in r["failures"]}
        self.assertIn("runtime: module produced an envelope", failed)
        # And it must NOT claim the module handled its failure cleanly.
        self.assertNotIn("runtime: exit code 1 declared (handled error)", failed)
        for c in r["checks"]:
            self.assertNotIn(c["check"], {
                "runtime: exit code 1 declared (handled error)",
            })

    def test_missing_module_exits_2(self):
        proc = subprocess.run(
            [sys.executable, TOOL, "/nonexistent/module/path"],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(proc.returncode, 2, "a bad path is a usage error, not a test failure")


class Documentation(unittest.TestCase):
    """The rules file is only worth anything while it is true. Guard it."""

    DOCS = ("AGENTS.md", "README.md", "spec/CONTRACT.md", "spec/MANIFEST.md")

    def _text(self, name):
        with open(os.path.join(ROOT, name)) as f:
            return f.read()

    def test_agents_md_exists_and_is_substantial(self):
        path = os.path.join(ROOT, "AGENTS.md")
        self.assertTrue(os.path.isfile(path), "AGENTS.md is the file agents read")
        self.assertGreater(len(self._text("AGENTS.md")), 4000,
                           "AGENTS.md must actually state the rules, not point elsewhere")

    def test_agents_md_has_the_sections_agents_need(self):
        text = self._text("AGENTS.md")
        for required in ("Contract invariants", "Rules for logging",
                         "Rules for type safety",
                         "Definition of done", "Working agreement", "Forbidden",
                         "Where things go"):
            self.assertIn(required, text, f"AGENTS.md lost its {required!r} section")

    def test_documented_paths_exist(self):
        """Every repo path named in the docs must actually be there."""
        import re
        pattern = re.compile(r"(?:examples|tests/fixtures|templates|tools)/[A-Za-z0-9_.-]+")
        missing = []
        for doc in self.DOCS:
            for match in pattern.findall(self._text(doc)):
                if "<" in match or match.endswith(":"):
                    continue
                if not os.path.exists(os.path.join(ROOT, match)):
                    missing.append(f"{doc}: {match}")
        self.assertEqual(missing, [], f"docs reference paths that do not exist: {missing}")

    def test_stated_test_counts_match_reality(self):
        """A doc that claims the wrong number of tests is the first sign of rot."""
        import re
        loader = unittest.TestLoader()
        start = os.path.dirname(os.path.abspath(__file__))
        suite = loader.discover(start, pattern="test_*.py", top_level_dir=start)
        actual = suite.countTestCases()

        # Match one unambiguous phrasing, present in both docs. A looser pattern
        # matched "python3 tests/..." as a claim of "3 tests".
        claims = []
        for doc in ("README.md", "AGENTS.md"):
            for m in re.finditer(r"(\d+)-test suite", self._text(doc)):
                claims.append((doc, int(m.group(1))))

        for doc, claimed in claims:
            self.assertEqual(claimed, actual,
                             f"{doc} claims {claimed} tests but there are {actual}. "
                             f"A rules file that lies about the suite teaches agents "
                             f"to distrust it. Update the number.")

    def test_agents_md_warns_about_shell_quoting_of_commit_messages(self):
        """A backtick in an inline commit message is command substitution: it eats
        the word. The rule exists because it happened; guard it from being deleted."""
        text = self._text("AGENTS.md")
        self.assertIn("git commit -F", text)
        self.assertIn("backticks in it are command", text)

    def test_readme_points_agents_at_the_rules(self):
        self.assertIn("AGENTS.md", self._text("README.md"),
                      "README.md must tell a reader the rules file exists")


class Scaffolder(unittest.TestCase):
    """A generated module must work, in every template language."""

    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp(prefix="lego-scaffold-")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _scaffold(self, name, lang, module_id):
        dest = os.path.join(self.tmp, name)
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "lego_new.py"), dest,
             "--id", module_id, "--title", "Test Module", "--lang", lang],
            capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(proc.returncode, 0,
                         f"scaffold failed:\n{proc.stdout}\n{proc.stderr}")
        return dest

    def _invoke(self, dest, module_id, lang="python"):
        entry = "src/main.py" if lang == "python" else "src/main.js"
        runner = "python3" if lang == "python" else "node"
        return subprocess.run(
            [runner, entry],
            input=json.dumps({"contract": "1.0", "callId": "c1",
                              "moduleId": module_id, "op": "run", "input": {}}),
            capture_output=True, text=True, cwd=dest, timeout=30,
        )

    def test_python_template_conforms_and_runs(self):
        dest = self._scaffold("py", "python", "t.python")
        r = conform(os.path.relpath(dest, ROOT))
        self.assertTrue(r["conforms"], r["failures"])
        proc = self._invoke(dest, "t.python", lang="python")
        self.assertEqual(json.loads(proc.stdout)["status"], "ok")

    def test_node_template_conforms_and_runs(self):
        dest = self._scaffold("js", "node", "t.node")
        r = conform(os.path.relpath(dest, ROOT))
        self.assertTrue(r["conforms"], r["failures"])
        proc = self._invoke(dest, "t.node", lang="node")
        self.assertEqual(json.loads(proc.stdout)["status"], "ok")

    def test_nest_is_the_default_language(self):
        dest = os.path.join(self.tmp, "default")
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "lego_new.py"), dest,
             "--id", "t.default", "--title", "Default", "--no-check"],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        with open(os.path.join(dest, "lego.json")) as f:
            m = json.load(f)
        self.assertEqual(m["command"], ["node", "dist/main.js"])
        self.assertIn("build", m, "a compiled module must declare how to build it")
        self.assertTrue(os.path.isfile(os.path.join(dest, "src/main.ts")))
        self.assertTrue(os.path.isfile(os.path.join(dest, "tsconfig.json")))

    def test_nest_scaffold_explains_the_build_step(self):
        """An unbuilt compiled module must not be reported as non-conforming."""
        dest = os.path.join(self.tmp, "nest-unbuilt")
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "lego_new.py"), dest,
             "--id", "t.nest", "--title", "Nest", "--lang", "nest"],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("npm ci", proc.stdout,
                      "the build hint must name the command that actually runs")
        self.assertNotIn("FAILED conformance", proc.stdout + proc.stderr)

    def test_nest_template_manifest_is_valid_shape(self):
        with open(os.path.join(ROOT, "templates/nest/lego.json")) as f:
            m = json.load(f)
        self.assertEqual(m["contract"], "1.0")
        self.assertEqual(m["command"][0], "node")
        self.assertIn("build", m)
        self.assertIn("fs:dist/**", m["effects"]["writes"],
                      "building writes to dist/ and must be declared")

    def test_rejects_bad_module_id(self):
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "lego_new.py"),
             os.path.join(self.tmp, "bad"), "--id", "nodot", "--title", "x"],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 2)


class SchemaValidator(unittest.TestCase):
    """The bundled subset validator must not be silently permissive."""

    def setUp(self):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import importlib
        self.mod = importlib.import_module("lego_conform")

    def test_missing_required_property(self):
        errors = self.mod.validate_schema({}, {"type": "object", "required": ["a"]})
        self.assertTrue(errors)

    def test_wrong_type(self):
        errors = self.mod.validate_schema({"a": 1}, {"type": "object",
                                                     "properties": {"a": {"type": "string"}}})
        self.assertTrue(errors)

    def test_additional_properties_false(self):
        errors = self.mod.validate_schema({"a": 1, "b": 2},
                                          {"type": "object", "properties": {"a": {}},
                                           "additionalProperties": False})
        self.assertTrue(errors)

    def test_valid_instance_passes(self):
        self.assertEqual(self.mod.validate_schema(
            {"a": "x"}, {"type": "object", "properties": {"a": {"type": "string"}}}), [])

    def test_bool_is_not_an_integer(self):
        """JSON Schema: true is not an integer, but Python's bool subclasses int."""
        errors = self.mod.validate_schema(True, {"type": "integer"})
        self.assertTrue(errors)

    def test_unsupported_keywords_are_reported_not_ignored_silently(self):
        found = self.mod.unsupported_keywords({"properties": {"a": {"type": "string"}},
                                               "oneOfSoft": []})
        self.assertEqual(found, {"oneOfSoft"})

    def test_synthesize_builds_minimal_valid_input(self):
        """The test subject must satisfy a strict schema, not be invented."""
        schema = {
            "type": "object",
            "required": ["text"],
            "properties": {"text": {"type": "string"}},
            "additionalProperties": False,
        }
        sample = self.mod.synthesize(schema)
        self.assertEqual(sample, {"text": ""})
        self.assertEqual(self.mod.validate_schema(sample, schema), [])

    def test_synthesize_respects_enum_and_const(self):
        self.assertEqual(self.mod.synthesize({"enum": ["a", "b"]}), "a")
        self.assertEqual(self.mod.synthesize({"const": 7}), 7)

    def test_property_names_are_not_keywords(self):
        """Regression: the walker must not treat property names as keywords."""
        found = self.mod.unsupported_keywords({
            "type": "object",
            "properties": {"echoed": {"type": "object"}, "keys": {"type": "array"}},
        })
        self.assertEqual(found, set())


if __name__ == "__main__":
    unittest.main(verbosity=2)
