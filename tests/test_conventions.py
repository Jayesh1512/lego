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


if __name__ == "__main__":
    unittest.main(verbosity=2)
