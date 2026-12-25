import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from matrix_artifact_guard.workflow_yaml import parse_workflow, WorkflowError


def cli(*args):
    return subprocess.run(
        [sys.executable, "-B", "-m", "matrix_artifact_guard", *map(str, args)],
        capture_output=True, encoding="utf-8", env=dict(os.environ, PYTHONUTF8="1")
    )


class YamlTests(unittest.TestCase):
    def test_duplicate_keys_are_errors(self):
        with self.assertRaisesRegex(WorkflowError, "duplicate YAML mapping key"):
            parse_workflow("jobs:\n  build: {}\n  build: {}\n")

    def test_unsafe_tags_and_aliases_are_rejected(self):
        for raw in (
            "jobs: !!python/object/apply:builtins.print [NO]",
            "jobs: &cycle {job: *cycle}",
            "jobs: {<<: {hello: world}}",
        ):
            with self.subTest(raw=raw), self.assertRaises(WorkflowError):
                parse_workflow(raw)

    def test_ambiguous_octal_and_decimal_numbers_are_not_guessed(self):
        for raw in ("012", "08", "0o7", "+17"):
            with self.subTest(raw=raw), self.assertRaisesRegex(WorkflowError, "unsupported integer syntax"):
                parse_workflow(f"jobs: {{build: {{strategy: {{matrix: {{value: [{raw}]}}}}}}}}")

    def test_malformed_scalars_are_clean_errors(self):
        for raw in ("!!bool maybe", "2026-99-99", "!!timestamp bad", "!!float bad"):
            with self.subTest(raw=raw), self.assertRaises(WorkflowError):
                parse_workflow(f"jobs: {{build: {{weird: {raw}, steps: []}}}}")
        with self.assertRaises(WorkflowError):
            parse_workflow("\\ud800".encode().decode("unicode_escape"))

    def test_exponent_number_not_silently_string(self):
        data = parse_workflow("jobs: {build: {strategy: {matrix: {value: [1e3, 1000]}}}}")
        self.assertEqual(type(data["jobs"]["build"]["strategy"]["matrix"]["value"][0]), float)

    def test_quotes_preserve_numeric_string(self):
        data = parse_workflow("jobs: {build: {strategy: {matrix: {value: ['3.10', '08']}}}}")
        self.assertEqual(data["jobs"]["build"]["strategy"]["matrix"]["value"], ["3.10", "08"])

    def test_depth_and_byte_caps(self):
        with self.assertRaisesRegex(WorkflowError, "nesting"):
            parse_workflow("jobs: {build: " + "[" * 100 + "0" + "]" * 100 + "}")
        with self.assertRaisesRegex(WorkflowError, "larger"):
            parse_workflow(" " * (1024 * 1024 + 1))


class CLITests(unittest.TestCase):
    def test_examples_and_exit_codes(self):
        bad = cli("examples/collision.yml", "--json")
        self.assertEqual(bad.returncode, 1, bad.stderr)
        self.assertEqual(len(json.loads(bad.stdout)["workflows"][0]["collisions"]), 2)
        good = cli("examples/unique.yml", "--lang", "tr")
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertIn("yinelenen ad bulunmadı", good.stdout)
        unknown = cli("examples/incomplete.yml", "--json")
        self.assertEqual(unknown.returncode, 3)
        self.assertTrue(json.loads(unknown.stdout)["workflows"][0]["incomplete"])
        self.assertEqual(cli("examples/incomplete.yml", "--allow-unknown").returncode, 0)
        self.assertEqual(cli("examples/collision.yml", "--allow-unknown").returncode, 1)

    def test_directory_files_are_separate_runs(self):
        with tempfile.TemporaryDirectory() as temp:
            content = """
on: push
jobs:
  job:
    steps:
      - uses: actions/upload-artifact@v4
        with: {name: shared, path: dist/}
"""
            for name in ("b.yaml", "a.yml"):
                (Path(temp) / name).write_text(content, encoding="utf-8")
            run = cli(temp, "--json")
            self.assertEqual(run.returncode, 0, run.stderr)
            reports = json.loads(run.stdout)["workflows"]
            self.assertEqual([report["file"] for report in reports], ["a.yml", "b.yaml"])
            self.assertTrue(all(not report["collisions"] for report in reports))
            self.assertNotIn(temp, run.stdout)

    def test_bad_yaml_reports_invalid_and_other_files_still_checked(self):
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / "bad.yml").write_text("jobs: {", encoding="utf-8")
            (Path(temp) / "valid.yml").write_text(
                "jobs: {build: {steps: [{uses: actions/checkout@v4}]}}", encoding="utf-8"
            )
            run = cli(temp, "--json")
            self.assertEqual(run.returncode, 2)
            reports = json.loads(run.stdout)["workflows"]
            self.assertEqual(reports[0]["status"], "invalid")
            self.assertEqual(reports[1]["status"], "no_known_collision")

    def test_missing_directory(self):
        run = cli("missing-input-dir", "--json")
        self.assertEqual(run.returncode, 2)
        self.assertEqual(json.loads(run.stdout)["workflows"][0]["status"], "invalid")

    def test_version_and_help(self):
        self.assertIn("0.1.0", cli("--version").stdout)
        self.assertIn("--allow-unknown", cli("--help").stdout)

    def test_own_workflow_has_on_key(self):
        report = parse_workflow(Path(".github/workflows/tests.yml").read_text(encoding="utf-8"))
        self.assertEqual(report["on"], ["push", "pull_request"])
