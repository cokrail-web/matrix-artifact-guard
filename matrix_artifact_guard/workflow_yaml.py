"""Bounded YAML parsing using a restricted PyYAML SafeLoader."""
from pathlib import Path
import re
import stat

import yaml
from yaml.events import AliasEvent
from yaml.nodes import MappingNode

MAX_FILE_BYTES = 1024 * 1024
MAX_NODES = 20_000
MAX_DEPTH = 48


class WorkflowError(ValueError):
    """The selected file cannot be safely or unambiguously analyzed."""


class WorkflowLoader(yaml.SafeLoader):
    """Never constructs Python objects or follows YAML aliases/merge keys."""

    # Copy lists: do not change global PyYAML defaults.
    yaml_implicit_resolvers = {
        key: [item for item in values if item[0] != "tag:yaml.org,2002:bool"]
        for key, values in yaml.SafeLoader.yaml_implicit_resolvers.items()
    }

    def __init__(self, stream):
        super().__init__(stream)
        self.node_count = 0
        self.depth = 0

    def compose_node(self, parent, index):
        if self.check_event(AliasEvent):
            raise WorkflowError("YAML aliases are not supported")
        if getattr(self.peek_event(), "tag", None) is not None:
            raise WorkflowError("explicit YAML tags are not supported")
        self.depth += 1
        self.node_count += 1
        try:
            if self.depth > MAX_DEPTH or self.node_count > MAX_NODES:
                raise WorkflowError("YAML nesting or node limit exceeded")
            return super().compose_node(parent, index)
        finally:
            self.depth -= 1

    def construct_mapping(self, node, deep=False):
        if not isinstance(node, MappingNode):
            raise WorkflowError("expected a YAML mapping")
        result = {}
        for key_node, value_node in node.value:
            if key_node.tag == "tag:yaml.org,2002:merge":
                raise WorkflowError("YAML merge keys are not supported")
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str):
                raise WorkflowError(
                    f"non-string YAML mapping key at line {key_node.start_mark.line + 1}"
                )
            if key in result:
                raise WorkflowError(
                    f"duplicate YAML mapping key at line {key_node.start_mark.line + 1}"
                )
            result[key] = self.construct_object(value_node, deep=deep)
        return result


WorkflowLoader.add_implicit_resolver(
    "tag:yaml.org,2002:bool",
    re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"),
    list("tTfF"),
)
# Catch numeric YAML 1.2 forms that PyYAML 1.1 may leave as strings.
WorkflowLoader.add_implicit_resolver(
    "tag:yaml.org,2002:int",
    re.compile(r"^[-+]?(?:[0-9]+|0[oOxX][0-9a-fA-F]+)$"),
    list("-+0123456789"),
)
WorkflowLoader.add_implicit_resolver(
    "tag:yaml.org,2002:float",
    re.compile(r"^[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)[eE][-+]?[0-9]+$"),
    list("-+.0123456789"),
)
# PyYAML's integer syntax is YAML 1.1, including leading-zero octal and
# sexagesimal notation. Reject ambiguous integer forms rather than guessing.
def _construct_int(loader, node):
    value = loader.construct_scalar(node)
    if not re.fullmatch(r"-?(0|[1-9][0-9]{0,14})", value):
        raise WorkflowError(
            f"unsupported integer syntax at line {node.start_mark.line + 1}; quote intended text"
        )
    return int(value)


WorkflowLoader.add_constructor("tag:yaml.org,2002:int", _construct_int)


def parse_workflow(text: str) -> dict:
    try:
        size = len(text.encode("utf-8"))
    except (UnicodeError, AttributeError):
        raise WorkflowError("workflow must be UTF-8 text") from None
    if size > MAX_FILE_BYTES:
        raise WorkflowError("workflow is larger than 1 MiB")
    try:
        data = yaml.load(text, Loader=WorkflowLoader)
    except WorkflowError:
        raise
    except (yaml.YAMLError, RecursionError, ValueError, KeyError, AttributeError,
            TypeError, OverflowError) as error:
        mark = getattr(error, "problem_mark", None)
        location = f" at line {mark.line + 1}" if mark is not None else ""
        # Do not print raw source lines or Python stack traces.
        raise WorkflowError(f"invalid or unsupported YAML{location}") from None
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), dict) or not data["jobs"]:
        raise WorkflowError("expected a workflow with a non-empty jobs mapping")
    return data


def read_workflow(path: Path) -> dict:
    try:
        if path.is_symlink() or not stat.S_ISREG(path.stat().st_mode):
            raise WorkflowError("expected a regular workflow file, not a symlink")
        with path.open("rb") as stream:
            data = stream.read(MAX_FILE_BYTES + 1)
    except OSError:
        raise WorkflowError("could not read the workflow file") from None
    if len(data) > MAX_FILE_BYTES:
        raise WorkflowError("workflow is larger than 1 MiB")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeError:
        raise WorkflowError("workflow must be UTF-8") from None
    return parse_workflow(text)
