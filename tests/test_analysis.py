import unittest

from matrix_artifact_guard.analysis import analyze, render, Unknown
from matrix_artifact_guard.workflow_yaml import parse_workflow


def upload(name="bundle", **options):
    return {"uses": "actions/upload-artifact@v4", "with": {"name": name, "path": "dist/", **options}}


def workflow(*jobs):
    return {"jobs": {f"job_{i}": job for i, job in enumerate(jobs, 1)}}


def job(*steps, matrix=None, **options):
    result = {"steps": list(steps), **options}
    if matrix is not None:
        result["strategy"] = {"matrix": matrix}
    return result


class AnalysisTests(unittest.TestCase):
    def test_partial_name_collision(self):
        report = analyze(workflow(job(upload("bundle-${{ matrix.os }}"),
                                      matrix={"os": ["a", "b"], "flavor": [1, 2]})), "ci.yml")
        self.assertEqual(report.named_uploads, 4)
        self.assertEqual(list(report.collisions), ["bundle-a", "bundle-b"])
        self.assertFalse(report.unknowns)

    def test_unique_names_across_both_axes(self):
        report = analyze(workflow(job(upload("${{ matrix.os }}-${{ matrix.flavor }}"),
                                      matrix={"os": ["a", "b"], "flavor": [1, 2]})), "ci.yml")
        self.assertEqual(report.status, "no_known_collision")
        self.assertEqual(report.named_uploads, 4)

    def test_cross_job_same_literal_and_repeated_step(self):
        report = analyze(workflow(job(upload(), upload()), job(upload())), "ci.yml")
        self.assertEqual(len(report.collisions["bundle"]), 3)
        self.assertEqual([o.location.job for o in report.collisions["bundle"]], ["job_1", "job_1", "job_2"])
        self.assertEqual([o.location.step for o in report.collisions["bundle"]], [1, 2, 1])

    def test_duplicate_matrix_rows_are_distinct_instances(self):
        report = analyze(workflow(job(upload(), matrix={"include": [{"flavor": 1}, {"flavor": 1}]})), "ci.yml")
        self.assertEqual([o.location.instance for o in report.collisions["bundle"]], [1, 2])

    def test_concatenation_and_scalar_stringification(self):
        report = analyze(workflow(job(upload("${{ matrix.a }}${{ matrix.b }}"),
            matrix={"include": [{"a": "ab", "b": "c"}, {"a": "a", "b": "bc"}]})), "ci.yml")
        self.assertEqual(len(report.collisions["abc"]), 2)
        report = analyze(workflow(job(upload("${{ matrix.key }}"), matrix={"key": [1, "1", True, "true"]})), "ci.yml")
        self.assertEqual(list(report.collisions), ["1", "true"])

    def test_simple_interpolation_case_hyphens_and_trim(self):
        self.assertEqual(render("  build-${{ Matrix.FOO-Bar }} ", {"foo-bar": "x"}), "build-x")

    def test_missing_matrix_key_and_other_expressions_are_unknown(self):
        for value in ("${{ matrix.missing }}", "${{ github.run_id }}", "${{ join(matrix.x, '-') }}", "${{ matrix.x }}-${{ env.foo }}"):
            with self.subTest(value=value), self.assertRaises(Unknown):
                render(value, {"x": "a"})

    def test_unknown_upload_inputs_not_silently_safe(self):
        missing_path = upload()
        del missing_path["with"]["path"]
        missing_name = upload()
        del missing_name["with"]["name"]
        report = analyze(workflow(job(
            missing_path, missing_name, upload(archive=False), upload(archive="${{ env.a }}"),
            upload(overwrite="${{ inputs.replace }}"), upload(name="${{ secrets.KEY }}"),
            upload(path="${{ steps.build.outputs.path }}"), upload(name=" "),
        )), "ci.yml")
        self.assertEqual(report.status, "incomplete")
        self.assertEqual([o.reason for o in report.unknowns], [
            "path_unknown", "default_name", "archive_unknown", "archive_unknown",
            "overwrite_unknown", "name_unknown", "path_unknown", "name_unknown",
        ])

    def test_dynamic_condition_and_reusable_workflow(self):
        conditional = upload()
        conditional["if"] = "${{ matrix.platform == 'linux' }}"
        report = analyze(workflow(
            job(conditional, matrix={"platform": ["linux", "windows"]}),
            job(upload(), **{"if": "github.ref == 'refs/heads/main'"}),
            {"uses": "example/repo/.github/workflows/job.yml@main"},
        ), "ci.yml")
        self.assertEqual([o.reason for o in report.unknowns],
                         ["step_condition", "step_condition", "job_condition", "reusable_workflow"])

    def test_literal_false_conditions_are_skipped(self):
        disabled = upload()
        disabled["if"] = "${{ false }}"
        report = analyze(workflow(job(disabled, upload()), job(upload(), **{"if": False})), "ci.yml")
        self.assertEqual(report.named_uploads, 1)
        self.assertEqual(report.status, "no_known_collision")

    def test_overwrite_is_not_safety_guarantee(self):
        report = analyze(workflow(job(upload(overwrite=True)), job(upload())), "ci.yml")
        self.assertEqual(report.status, "potential_collisions")
        self.assertTrue(report.collisions["bundle"][0].overwrite)

    def test_unknown_coexists_with_collision(self):
        report = analyze(workflow(job(upload(), upload(), upload("${{ env.x }}"))), "ci.yml")
        self.assertEqual(report.status, "potential_collisions")
        self.assertTrue(report.to_dict()["incomplete"])

    def test_output_budget_preserves_findings_and_marks_incomplete(self):
        steps = [upload() for _ in range(40)]
        report = analyze(workflow(job(*steps, matrix={"a": ["🐱" * 200] * 256})), "bounded.yml")
        self.assertEqual(report.status, "potential_collisions")
        self.assertTrue(report.to_dict()["incomplete"])
        self.assertEqual(report.unknowns[-1].reason, "output_limit")
        self.assertLess(report.named_uploads, 10240)

    def test_unknown_action_refs_and_local_composite(self):
        report = analyze(workflow(job(
            {"uses": "actions/upload-artifact@v3"},
            {"uses": "actions/upload-artifact@0123456789012345678901234567890123456789"},
            {"uses": "./.github/actions/build"},
            {"uses": "${{ env.action }}"},
        )), "ci.yml")
        self.assertEqual([x.reason for x in report.unknowns],
                         ["upload_version_unsupported", "upload_version_unsupported", "local_action", "dynamic_action"])

    def test_yaml_true_false_and_on_off_stay_distinct(self):
        data = parse_workflow("""
on: push
jobs:
  example:
    strategy:
      matrix:
        mode: [on, off, true, 'true']
    steps:
      - uses: actions/upload-artifact@v4
        with:
          name: '${{ matrix.mode }}'
          path: dist/
""")
        self.assertEqual(data["on"], "push")
        report = analyze(data, "ci.yml")
        self.assertEqual(list(report.collisions), ["true"])
        self.assertEqual(report.named_uploads, 4)
