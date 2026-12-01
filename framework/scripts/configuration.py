"""Read the unified declaration and resolve its engineering workspace."""

from pathlib import Path

import workflow
import yaml


def load(path: Path) -> tuple[Path, list[str]]:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or set(document) != {"workspace", "targets"}:
        raise ValueError("configuration must contain workspace and targets")
    workspace = document["workspace"]
    if not isinstance(workspace, str) or not workspace.strip():
        raise ValueError("workspace must be a non-empty path")
    targets = workflow.validate_targets(document["targets"])
    return (path.absolute().parent / workspace).resolve(), targets
