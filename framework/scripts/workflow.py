"""Task selection and its composition over the complete component registry."""

from __future__ import annotations

import rules


def validate_targets(targets) -> list[str]:
    """Normalize engineering conclusions, not an ordered execution plan."""
    if (
        not isinstance(targets, list)
        or not targets
        or not all(isinstance(name, str) for name in targets)
    ):
        raise ValueError("targets must be a non-empty list of task names")
    unknown = set(targets) - set(rules.proof_tasks())
    if unknown:
        raise ValueError(f"targets do not name engineering tasks: {sorted(unknown)}")
    return sorted(set(targets))


def selection(events: list[dict]) -> tuple[int, dict] | None:
    for index in range(len(events) - 1, -1, -1):
        if events[index]["type"] == "workflow":
            return index, events[index]
    return None


def closure(names) -> set[str]:
    required, pending = set(), list(names)
    while pending:
        name = pending.pop()
        if name not in required:
            required.add(name)
            pending.extend(rules.dependencies(name))
    return required


def recorded_scope(events: list[dict]) -> set[str]:
    """Conclusions selected or actually worked on in this configuration's history."""
    selected = selection(events)
    if selected is None:
        return set()
    start, configuration = selected
    names = set(configuration["targets"])
    names.update(
        event["rule"]
        for event in events[start + 1 :]
        if event["type"] == "dispatch"
        and event["rule"] in rules.RULES
        and rules.RULES[event["rule"]].proof is not None
    )
    return closure(names)
