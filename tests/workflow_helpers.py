"""Explicit all-task configuration for pre-existing full-pipeline scenarios."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "framework/scripts"))
import rules  # noqa: E402
import schedule  # noqa: E402
import store  # noqa: E402
import workflow  # noqa: E402


def configure_all(module):
    if workflow.selection(store.read_events(module)) is None:
        store.append_event(
            module,
            {"type": "workflow", "targets": sorted(rules.proof_tasks())},
            "2026-07-10T00:00:00.000000Z",
        )


def decide_all(module, **flags):
    configure_all(module)
    return schedule.decide(module, store.read_events(module), **flags)
