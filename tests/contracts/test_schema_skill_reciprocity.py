"""Any generated result field cited by a skill must exist in the schemas.

Task CLIs construct the envelopes; their generated field inventory need not be in prompts.
"""

import re

import pytest
from skills_source import PLUGIN_ROOT, load_task_schema

from framework.scripts.rules import FORWARD_PRIORITY


def schema_all_task_specific_props(task: str) -> set[str]:
    """Return every property declared under task_specific (required or not)."""
    schema = load_task_schema(task)
    props: set[str] = set()
    for entry in schema.get("allOf", []):
        ss = entry.get("properties", {}).get("task_specific", {})
        props.update(ss.get("properties", {}).keys())
    return props


def all_known_task_specific_props() -> set[str]:
    """Union of task_specific.properties across every task's schema."""
    seen: set[str] = set()
    for task in FORWARD_PRIORITY:
        seen.update(schema_all_task_specific_props(task))
    return seen


TASK_SPECIFIC_TOKEN_RE = re.compile(r"task_specific\.([a-zA-Z_][a-zA-Z0-9_]*)")


@pytest.mark.parametrize("task", FORWARD_PRIORITY)
def test_skill_task_specific_tokens_exist_in_schema(task: str) -> None:
    """Every `task_specific.X` cited in SKILL.md exists in SOME task's schema."""
    skill_text = (PLUGIN_ROOT / "skills" / task / "SKILL.md").read_text(
        encoding="utf-8"
    )
    cited = set(TASK_SPECIFIC_TOKEN_RE.findall(skill_text))
    if not cited:
        pytest.skip(f"{task} SKILL.md cites no task_specific.* tokens")

    known = all_known_task_specific_props()
    orphans = sorted(cited - known)
    assert not orphans, (
        f"skill {task}: SKILL.md cites task_specific.{{{', '.join(orphans)}}} "
        f"but no task's schema declares them. Either the field was "
        f"renamed/removed and SKILL.md wasn't updated, or the citation is a typo."
    )
