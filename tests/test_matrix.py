import unittest

from matrix_artifact_guard.matrix import MatrixUnknown, expand_matrix


class MatrixTests(unittest.TestCase):
    def test_cartesian_order_and_duplicate_rows(self):
        self.assertEqual(expand_matrix({"os": ["a", "a"], "target": [1, 2]}), [
            {"os": "a", "target": 1}, {"os": "a", "target": 2},
            {"os": "a", "target": 1}, {"os": "a", "target": 2},
        ])

    def test_include_updates_originals_only(self):
        rows = expand_matrix({
            "platform": ["linux", "windows"], "target": ["debug", "release"],
            "include": [
                {"color": "blue"}, {"target": "debug", "color": "red"},
                {"platform": "linux", "mode": "fast"},
                {"platform": "macos"}, {"platform": "macos", "target": "debug"},
            ],
        })
        self.assertEqual(rows, [
            {"platform": "linux", "target": "debug", "color": "red", "mode": "fast"},
            {"platform": "linux", "target": "release", "color": "blue", "mode": "fast"},
            {"platform": "windows", "target": "debug", "color": "red"},
            {"platform": "windows", "target": "release", "color": "blue"},
            {"platform": "macos"}, {"platform": "macos", "target": "debug"},
        ])

    def test_partial_exclude_then_restore(self):
        rows = expand_matrix({
            "os": ["linux", "windows"], "target": ["debug", "release"],
            "exclude": [{"os": "linux"}], "include": [{"os": "linux", "target": "release"}],
        })
        self.assertEqual(rows, [
            {"os": "windows", "target": "debug"},
            {"os": "windows", "target": "release"},
            {"os": "linux", "target": "release"},
        ])

    def test_include_only_keeps_duplicates(self):
        rows = expand_matrix({"include": [{"target": "debug"}, {"target": "debug"}]})
        self.assertEqual(rows, [{"target": "debug"}, {"target": "debug"}])

    def test_case_insensitive_keys(self):
        rows = expand_matrix({"OS": ["linux", "windows"], "exclude": [{"os": "linux"}]})
        self.assertEqual(rows, [{"os": "windows"}])

    def test_ambiguous_case_keys(self):
        with self.assertRaisesRegex(MatrixUnknown, "matrix_key_ambiguous"):
            expand_matrix({"os": ["a"], "OS": ["b"]})

    def test_ambiguous_case_value_comparison(self):
        with self.assertRaisesRegex(MatrixUnknown, "matrix_comparison_ambiguous"):
            expand_matrix({"os": ["linux"], "exclude": [{"os": "LINUX"}]})

    def test_ambiguous_mixed_type_comparison(self):
        with self.assertRaisesRegex(MatrixUnknown, "matrix_comparison_ambiguous"):
            expand_matrix({"version": [1, "1"], "include": [{"version": "1"}]})

    def test_unknown_dynamic_axes_objects_floats_and_big_numbers(self):
        for spec in (
            "${{ fromJSON(needs.a.outputs.axes) }}",
            {"os": "${{ fromJSON(inputs.os) }}"},
            {"os": [{"label": "x"}]}, {"version": [3.10]}, {"x": [10**15]},
            {"x": ["${{ inputs.x }}"]}, {"x": []},
        ):
            with self.subTest(spec=spec), self.assertRaises(MatrixUnknown):
                expand_matrix(spec)

    def test_product_cap_and_include_cap(self):
        self.assertEqual(len(expand_matrix({"x": list(range(256))})), 256)
        for spec in (
            {"x": list(range(17)), "y": list(range(16))},
            {"x": list(range(256)), "include": [{"x": 256}]},
        ):
            with self.subTest(spec=spec), self.assertRaisesRegex(MatrixUnknown, "matrix_limit"):
                expand_matrix(spec)
