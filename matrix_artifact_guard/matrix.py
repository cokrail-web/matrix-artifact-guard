"""Conservative expansion of literal, scalar GitHub Actions matrices."""
from itertools import product
import math
import re

MAX_MATRIX_ROWS = 256
MAX_AXES = 16
MAX_SCALAR_CHARS = 256
MAX_ROW_CHARS = 1024
MAX_INTEGER = 999_999_999
KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")
Scalar = str | bool | int
Row = dict[str, Scalar]


class MatrixUnknown(ValueError):
    """The matrix is dynamic, unsupported or outside the bounded subset."""


def scalar(value) -> Scalar:
    if type(value) is bool:
        return value
    if type(value) is int and abs(value) <= MAX_INTEGER:
        return value
    if type(value) is str and len(value) <= MAX_SCALAR_CHARS and "${{" not in value:
        return value
    raise MatrixUnknown("matrix_value_unsupported")


def normalized_mapping(value) -> dict:
    if not isinstance(value, dict) or len(value) > MAX_AXES + 2:
        raise MatrixUnknown("matrix_mapping_unsupported")
    result = {}
    for key, item in value.items():
        if not isinstance(key, str) or len(key) > 64 or not KEY.fullmatch(key):
            raise MatrixUnknown("matrix_key_unsupported")
        normalized = key.lower()
        if normalized in result:
            raise MatrixUnknown("matrix_key_ambiguous")
        result[normalized] = item
    return result


def entries(value) -> list[Row]:
    if not isinstance(value, list) or len(value) > MAX_MATRIX_ROWS:
        raise MatrixUnknown("matrix_include_exclude_unsupported")
    rows = []
    for entry in value:
        mapping = normalized_mapping(entry)
        if not mapping or len(mapping) > MAX_AXES:
            raise MatrixUnknown("matrix_include_exclude_unsupported")
        rows.append({key: scalar(item) for key, item in mapping.items()})
    return rows


def same(left: Scalar, right: Scalar) -> bool:
    # Exact scalar type equality; Python bool is a subclass of int.
    return type(left) is type(right) and left == right


def matches(row: Row, pattern: Row) -> bool:
    return all(key in row and same(row[key], value) for key, value in pattern.items())


def row_budget(row: Row) -> bool:
    return sum(len(key) + len(str(value)) for key, value in row.items()) <= MAX_ROW_CHARS


def compare_subset(axes: dict[str, list[Scalar]], entries: list[Row]) -> None:
    # Do not infer mixed-type or case-only axis matches with uncertain semantics.
    for entry in entries:
        for key, value in entry.items():
            for original in axes.get(key, []):
                if type(original) is not type(value):
                    raise MatrixUnknown("matrix_comparison_ambiguous")
                if (type(original) is str and original != value
                        and original.casefold() == value.casefold()):
                    raise MatrixUnknown("matrix_comparison_ambiguous")


def expand_matrix(matrix) -> list[Row]:
    """Cartesian axes, partial exclusions, then ordered includes.

    Include entries can update/extend original surviving rows only without
    changing an existing axis value. Earlier include-only extras can be
    overridden. Incompatible entries become independent rows, and are never
    used as originals for later includes.
    """
    config = normalized_mapping(matrix)
    includes = entries(config.pop("include", []))
    excludes = entries(config.pop("exclude", []))
    if len(config) > MAX_AXES:
        raise MatrixUnknown("matrix_limit")
    if not config:
        if excludes or not includes:
            raise MatrixUnknown("matrix_include_exclude_unsupported")
        if any(not row_budget(row) for row in includes):
            raise MatrixUnknown("matrix_limit")
        return includes
    axes = {}
    for key, values in config.items():
        if not isinstance(values, list) or not values or len(values) > MAX_MATRIX_ROWS:
            raise MatrixUnknown("matrix_axis_unsupported")
        axes[key] = [scalar(value) for value in values]
    # Cap before allocating products; never silently truncate.
    if math.prod(map(len, axes.values())) > MAX_MATRIX_ROWS:
        raise MatrixUnknown("matrix_limit")
    # Exclusion keys not belonging to any axis are outside the supported
    # subset. Avoid implying a no-op where validation may differ.
    if any(not set(entry).issubset(axes) for entry in excludes):
        raise MatrixUnknown("matrix_include_exclude_unsupported")
    compare_subset(axes, [*excludes, *includes])
    originals: list[Row] = []
    for values in product(*axes.values()):
        row = dict(zip(axes, values))
        if not any(matches(row, ex) for ex in excludes):
            if not row_budget(row):
                raise MatrixUnknown("matrix_limit")
            originals.append(row)
    # Keep original axis values separate from the mutable enrichment.
    enriched = [dict(row) for row in originals]
    extras: list[Row] = []
    for include in includes:
        compatible = [
            index for index, original in enumerate(originals)
            if all(key not in original or same(original[key], val) for key, val in include.items())
        ]
        if compatible:
            for index in compatible:
                enriched[index].update(include)
        else:
            extras.append(dict(include))
        if len(enriched) + len(extras) > MAX_MATRIX_ROWS:
            raise MatrixUnknown("matrix_limit")
        if any(len(row) > MAX_AXES for row in enriched):
            raise MatrixUnknown("matrix_limit")
    result = enriched + extras
    if any(not row_budget(row) for row in result):
        raise MatrixUnknown("matrix_limit")
    if not result:
        raise MatrixUnknown("matrix_empty")
    return result
