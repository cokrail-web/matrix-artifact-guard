"""Find potential exact-name collisions without executing a workflow."""
from dataclasses import asdict, dataclass, field
import json
import re

from .matrix import KEY, MatrixUnknown, Row, expand_matrix

# Versions with immutable artifacts. Unknown refs are not guessed.
UPLOAD = re.compile(r"^actions/upload-artifact@v[4-7](?:\.[0-9]+){0,2}$", re.IGNORECASE)
UPLOAD_PREFIX = "actions/upload-artifact"
INTERPOLATION = re.compile(
    r"\$\{\{\s*matrix\.([A-Za-z_][A-Za-z0-9_-]*)\s*\}\}", re.IGNORECASE
)
BAD_ARTIFACT_NAME = re.compile(r'[\x00-\x1f\x7f"<>|:*?/\\]')
MAX_RENDERED = 4096
MAX_NAME_CHARS = 256
MAX_CANDIDATES = 4096
MAX_REPORT_COST = 512 * 1024


class Unknown(ValueError):
    """A runtime-dependent value cannot safely be rendered."""


@dataclass(frozen=True)
class Location:
    job: str
    step: int | None = None  # one-based source list index
    instance: int | None = None  # one-based static expansion index


@dataclass(frozen=True)
class Occurrence:
    location: Location
    matrix: Row
    overwrite: bool


@dataclass(frozen=True)
class Unresolved:
    location: Location
    reason: str
    matrix: Row | None = None


@dataclass
class WorkflowReport:
    file: str
    examined_uploads: int = 0
    named_uploads: int = 0
    collisions: dict[str, list[Occurrence]] = field(default_factory=dict)
    unknowns: list[Unresolved] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        if self.errors:
            return "invalid"
        if self.collisions:
            return "potential_collisions"
        if self.unknowns:
            return "incomplete"
        return "no_known_collision"

    def to_dict(self) -> dict:
        return {**asdict(self), "status": self.status, "incomplete": bool(self.unknowns or self.errors)}


def render(value, matrix: Row) -> str:
    """Only literal strings and simple matrix.key interpolations."""
    if not isinstance(value, str) or len(value) > MAX_RENDERED:
        raise Unknown("value_unsupported")

    def substitute(match):
        key = match.group(1).lower()
        if key not in matrix:
            raise Unknown("matrix_key_missing")
        item = matrix[key]
        return ("true" if item else "false") if type(item) is bool else str(item)

    rendered = INTERPOLATION.sub(substitute, value)
    if "${{" in rendered or len(rendered) > MAX_RENDERED:
        raise Unknown("expression_unsupported")
    return rendered.strip()


def condition(value) -> bool | None:
    """Recognize only true/false; every other condition stays unknown."""
    if type(value) is bool:
        return value
    if isinstance(value, str):
        expression = value.strip()
        if expression.startswith("${{") and expression.endswith("}}"):
            expression = expression[3:-2].strip()
        if expression.lower() in ("true", "false"):
            return expression.lower() == "true"
    return None


def option(value) -> bool | None:
    if type(value) is bool:
        return value
    if isinstance(value, str) and value.strip() in (
        "true", "True", "TRUE", "false", "False", "FALSE"
    ):
        return value.strip().lower() == "true"
    return None


def _job_conditions(job: dict) -> bool | None:
    return True if "if" not in job else condition(job["if"])


def _kind(step) -> str:
    if not isinstance(step, dict):
        return "invalid_step"
    if "uses" not in step:
        return "other"
    ref = step["uses"]
    if not isinstance(ref, str) or "${{" in ref:
        return "dynamic_action"
    ref = ref.strip()
    if ref.lower().startswith(UPLOAD_PREFIX + "@") or ref.lower() == UPLOAD_PREFIX:
        return "upload" if UPLOAD.fullmatch(ref) else "upload_version_unsupported"
    if ref.startswith("./") or ref.startswith(".\\"):
        return "local_action"
    return "other"


def _matrix_rows(job: dict) -> list[Row]:
    if "strategy" not in job:
        return [{}]
    strategy = job["strategy"]
    if not isinstance(strategy, dict):
        raise MatrixUnknown("matrix_mapping_unsupported")
    if "matrix" not in strategy:
        return [{}]
    return expand_matrix(strategy["matrix"])


def _upload(step: dict, matrix: Row) -> tuple[str, bool]:
    inputs = step.get("with")
    if not isinstance(inputs, dict):
        raise Unknown("inputs_unknown")
    # Inputs can be case-insensitive; ambiguity is not guessed.
    normalized = {}
    for key, value in inputs.items():
        name = key.lower()
        if name in normalized:
            raise Unknown("inputs_unknown")
        normalized[name] = value
    archive = option(normalized.get("archive", True))
    if archive is not True:
        raise Unknown("archive_unknown")
    overwrite = option(normalized.get("overwrite", False))
    if overwrite is None:
        raise Unknown("overwrite_unknown")
    if "name" not in normalized:
        # A default name may itself collide; keep this as explicit coverage gap.
        raise Unknown("default_name")
    try:
        name = render(normalized["name"], matrix)
    except Unknown:
        raise Unknown("name_unknown") from None
    if not name or len(name) > MAX_NAME_CHARS or BAD_ARTIFACT_NAME.search(name):
        raise Unknown("name_unknown")
    # Path affects whether an upload occurs; accept only statically described
    # paths. Do not open, glob or resolve them, or claim the files exist.
    try:
        path = render(normalized.get("path"), matrix)
    except Unknown:
        raise Unknown("path_unknown") from None
    if not path:
        raise Unknown("path_unknown")
    return name, overwrite


def analyze(data: dict, filename: str) -> WorkflowReport:
    """Analyze one workflow, never compare independent workflow runs."""
    report = WorkflowReport(file=filename)
    names: dict[str, list[Occurrence]] = {}
    seen = 0
    budget = 0
    stop = False

    def charge(item, artifact=""):
        nonlocal budget, stop
        # Conservative cost for escaping, repeated name and pretty-print
        # formatting. Charge before retaining every candidate or unknown.
        cost = len(json.dumps(asdict(item), ensure_ascii=True)) + len(json.dumps(artifact, ensure_ascii=True)) + 512
        if budget + cost > MAX_REPORT_COST:
            if not stop:
                report.unknowns.append(Unresolved(item.location, "output_limit"))
            stop = True
            return False
        budget += cost
        return True

    def unresolved(job, reason, step=None, instance=None, matrix=None):
        item = Unresolved(Location(job, step, instance), reason, matrix)
        if charge(item):
            report.unknowns.append(item)

    # Input parser bounds map nodes; add independent expansion/output bounds.
    for job_index, (job_name, job) in enumerate(data["jobs"].items(), 1):
        if stop:
            break
        if len(job_name) > 128 or not KEY.fullmatch(job_name):
            unresolved(f"<invalid job {job_index}>", "invalid_job")
            continue
        if not isinstance(job, dict):
            unresolved(job_name, "invalid_job")
            continue
        job_condition = _job_conditions(job)
        if job_condition is False:
            continue
        if "uses" in job:
            unresolved(job_name, "reusable_workflow")
            continue
        steps = job.get("steps")
        if not isinstance(steps, list):
            unresolved(job_name, "invalid_job")
            continue
        candidates = []
        for index, step in enumerate(steps, 1):
            kind = _kind(step)
            if kind == "other":
                continue
            if isinstance(step, dict) and "if" in step and condition(step["if"]) is False:
                continue
            candidates.append((index, step, kind))
        if not candidates:
            continue
        if job_condition is None:
            unresolved(job_name, "job_condition")
            continue
        try:
            rows = _matrix_rows(job)
        except MatrixUnknown as error:
            unresolved(job_name, str(error))
            continue
        for instance, row in enumerate(rows, 1):
            for index, step, kind in candidates:
                if stop:
                    break
                if seen >= MAX_CANDIDATES:
                    unresolved(job_name, "candidate_limit")
                    stop = True
                    break
                seen += 1
                if kind != "upload":
                    unresolved(job_name, kind, index, instance, row)
                    continue
                report.examined_uploads += 1
                if "if" in step and condition(step["if"]) is None:
                    unresolved(job_name, "step_condition", index, instance, row)
                    continue
                try:
                    artifact, overwrite = _upload(step, row)
                except Unknown as error:
                    unresolved(job_name, str(error), index, instance, row)
                    continue
                occurrence = Occurrence(Location(job_name, index, instance), dict(row), overwrite)
                if not charge(occurrence, artifact):
                    break
                report.named_uploads += 1
                names.setdefault(artifact, []).append(occurrence)
            if stop:
                break
        if stop:
            break
    report.collisions = {name: occurrences for name, occurrences in sorted(names.items()) if len(occurrences) > 1}
    return report
