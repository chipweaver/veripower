"""Shared skill discovery and schema loading for regression tests.

SKILL_DIRS comes from installed skill directories rather than the task registry,
so non-task skills are checked too. PLUGIN_ROOT is relative to this file.
"""

import json
from pathlib import Path

PLUGIN_ROOT: Path = Path(__file__).resolve().parents[1]


# Derived live from the filesystem (the source of truth) — every skills/<name>/
# with a SKILL.md. Not a hand-maintained list: a new skill is auto-covered by
# the contract lints, and there is nothing to drift.
def skill_names(root: Path) -> list[str]:
    return sorted(path.parent.name for path in (root / "skills").glob("*/SKILL.md"))


SKILL_DIRS: list[str] = skill_names(PLUGIN_ROOT)


def load_task_schema(task: str) -> dict:
    """Parse skills/<task>/references/result.schema.json."""
    path = PLUGIN_ROOT / "skills" / task / "references" / "result.schema.json"
    return json.loads(path.read_text(encoding="utf-8"))
