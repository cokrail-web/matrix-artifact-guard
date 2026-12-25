# Matrix Artifact Guard

[Read in Turkish](README.tr.md) · 0.1.0 (alpha)

Find **potential artifact-name collisions** in GitHub Actions before a workflow
runs. Two matrix instances or separate upload steps may compute the same
artifact name even when every axis combination differs. Modern versions
of the official upload action expect distinct artifact names per workflow run.

See [actions/upload-artifact's README](https://github.com/actions/upload-artifact#not-uploading-to-the-same-artifact)
and [the community report about unarchived artifact names](https://github.com/actions/upload-artifact/issues/785).
The latter has different semantics when archive is disabled; this tool leaves
that case unresolved. The [GitHub matrix guide](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/run-job-variations)
and [workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#jobsjob_idstrategymatrix)
describe include/exclude behavior. This project is independent and not affiliated
with GitHub or the upstream maintainers.

## Quick start

Python 3.11 or newer and PyYAML 6.0.3. In a virtual environment created from
the extracted source:

~~~sh
python -m pip install -r requirements.txt
python -m matrix_artifact_guard .github/workflows
~~~

From the source, `python -m pip install .` optionally installs the
`matrix-artifact-guard` command. Dependency installation may require
internet access; analysis does not. With PyYAML installed, module execution
from the source directory only needs local files.

~~~sh
python -m matrix_artifact_guard examples/collision.yml
python -m matrix_artifact_guard examples/unique.yml --lang tr
python -m matrix_artifact_guard examples/incomplete.yml --json
~~~

The first synthetic example reports two repeated names (one per OS, shared
by debug and release). The second has four unique names. The third reports
two unresolved paths. They demonstrate name analysis, not a runnable build.
Give a file or directory; only immediate `.yml` and `.yaml` files
are checked. The default is `.github/workflows`. Separate workflow files
are separate runs; names are never compared across them.

| Exit | Meaning |
| --- | --- |
| 0 | No repeats among supported concrete names and no reported gaps |
| 1 | Potential repeated artifact names (may coexist with unknowns) |
| 2 | Invalid or unreadable input (other valid files may still be checked) |
| 3 | Incomplete analysis; unresolved candidates but no known repeat |

`--allow-unknown` turns exit 3 into 0 while preserving unknowns in the
report; findings and invalid input still fail. Text is available in English
or Turkish. Help and raw YAML-error descriptions remain English.

`--json` emits schema version 1: per workflow, `file` (basename),
`status`, `incomplete`, `named_uploads`,
`examined_uploads`, `collisions` (grouped by exact name),
`unknowns` (location and reason), and `errors`. Locations use the
job ID plus one-based source step position and static matrix instance index.
The report includes names, locations, matrix values and overwrite flags.
It does not print source text, resolved absolute paths, artifact contents or
runtime values of secrets. Real project values may still be sensitive:
review output before sharing.

## Supported subset

- Direct `actions/upload-artifact@v4`, `@v5`, `@v6`,
  `@v7` and numeric minor or patch tags of those majors. Other versions,
  SHA pins and branch references to this action are unresolved.
- Non-matrix jobs have one instance. Literal scalar matrix axes expand in
  Cartesian order; partial exclusions run first, then ordered includes can
  enrich the original surviving rows or append independent rows. Separate
  steps and identical rows count as distinct occurrences.
- Scalar values are strings (quote software versions such as `"3.10"`),
  small integers (absolute value ≤ 999,999,999), or booleans. Matrix keys are
  case-insensitive. Case-only duplicate keys are unresolved.
  Include/exclude matches typed exact values within the unambiguous subset;
  mixed-type or case-only comparisons against an axis are unresolved.
- Explicit string names with literal text and simple interpolations such as
  `bundle-${{ matrix.os }}-${{ matrix.target }}`. Exact,
  case-sensitive names are compared after surrounding whitespace is trimmed.
  A simple interpolated path is accepted, but never opened or globbed.
- Literal true/false job or step conditions only. Other explicit conditions
  are unresolved. Literal `overwrite: true` does not suppress a repeated
  name: replacement or a race might occur instead of an ordinary failure.
- Omitted or literal-true archive. Disabled/dynamic archive, missing/default
  names, unknown paths, unsupported inputs and dynamic expressions are
  unresolved. Local composite actions and reusable workflow calls are
  unresolved; remote third-party action internals are outside this scope.
- A restricted PyYAML SafeLoader preserves the `on` key, rejects explicit
  tags, aliases, merge keys, duplicate mapping keys and ambiguous integer
  syntax. Float/object/null matrix values are unresolved. Not a complete
  YAML 1.2 parser or an Actions syntax validator.

## Limits and privacy

Limits: UTF-8, 1 MiB per file, up to 64 immediate files, 20,000 YAML nodes,
depth 48, 256 matrix rows, 16 axes, bounded input value/row lengths and
4,096 candidate step instances per workflow, plus a conservative 512 KiB\nestimated per-workflow retained-report budget. Exceeding expansion/output bounds
creates an unresolved result. Symlink inputs and files are rejected.
These are analyzer bounds, not GitHub workflow validation rules.

A hit is **potential repeated name**, not proof of a runtime failure.
Steps may not run, file patterns may match nothing, jobs may fail or be
canceled, workflows may be invalid, the platform may behave differently, and
overwrite may replace data. A clean report is not a guarantee. This tool
does not execute workflows, resolve secrets, read other actions or path
contents, evaluate arbitrary expressions, inspect output artifacts or
simulate runtime ordering, conditions, permissions, case-only artifact-name
similarities or identities across runs. It does not send network requests or
change files during analysis.

Use a job-specific prefix and all necessary axes in a proposed fix. For
example, using only OS can repeat across the debug and release variants.

## Tests and contribution

~~~sh
python -m unittest discover -s tests -v
~~~

The tests use original synthetic workflows and temporary files. The proposed
GitHub Actions configuration is pinned to verified action commit IDs,
requests read-only contents permission and runs on Python 3.11 and 3.12.
Hosted CI has not run from this source archive. Examples are not installed
as repository workflows.

For bug reports, share a minimal synthetic workflow and expected versus actual
exit code. Never share credentials or private source code. Use private
security reporting if enabled. License: [MIT](LICENSE).
