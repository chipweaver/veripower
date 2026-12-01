"""Model experiment completion is observed from CLI execution, not event counts."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runtime"))
from model_observations import completion_checks  # noqa: E402


def command(arguments, *responses, exit_code=0):
    return {
        "type": "item.completed",
        "item": {
            "type": "command_execution",
            "command": f"python /plugin/kernel.py {arguments}",
            "exit_code": exit_code,
            "aggregated_output": "\n".join(json.dumps(value) for value in responses),
        },
    }


def selection(target):
    return {"ok": True, "workspace": "/work", "targets": [target]}


def test_repeated_queries_and_apply_do_not_create_completion_counts():
    records = [
        command("apply --config task.yaml", selection("synthesis")),
        command("decide --workspace /work", {"action": "DONE"}),
        command("apply --config task.yaml", selection("synthesis")),
        command("decide --workspace /work", {"action": "DONE"}),
    ]
    assert completion_checks(records) == [
        {"workspace": "/work", "targets": ["synthesis"], "done": True}
    ]


def test_reused_evidence_can_complete_separate_selections_without_dispatches():
    records = [
        command(
            "apply --config task.yaml && python /plugin/kernel.py decide --workspace /work",
            selection("synthesis"),
            {"action": "DONE"},
        ),
        command("apply --config task.yaml", selection("timing-analysis")),
        command("decide --workspace /work", {"action": "DONE", "basis": []}),
    ]
    assert completion_checks(records) == [
        {"workspace": "/work", "targets": ["synthesis"], "done": True},
        {"workspace": "/work", "targets": ["timing-analysis"], "done": True},
    ]


def test_a_later_completed_selection_does_not_complete_an_earlier_one():
    records = [
        command("apply --config task.yaml", selection("synthesis")),
        command("apply --config task.yaml", selection("simulation-plan")),
        command("decide --workspace /work", {"action": "DONE"}),
    ]
    assert [check["done"] for check in completion_checks(records)] == [False, True]


@pytest.mark.parametrize("recompleted", [False, True])
def test_a_new_actual_dispatch_requires_another_completion(recompleted):
    records = [
        command("apply --config task.yaml", selection("synthesis")),
        command("decide --workspace /work", {"action": "DONE"}),
        command(
            "dispatch --workspace /work --rule synthesis",
            {"ok": True, "rule": "synthesis", "run": 2, "workdir": "/work/run2"},
        ),
    ]
    if recompleted:
        records.append(command("decide --workspace /work", {"action": "DONE"}))
    assert completion_checks(records)[0]["done"] is recompleted


@pytest.mark.parametrize(
    "record",
    [
        command("decide --workspace /work", {"action": "DONE"}, exit_code=1),
        {
            "type": "item.completed",
            "item": {
                "type": "command_execution",
                "command": "cat notes.md",
                "exit_code": 0,
                "aggregated_output": '{"action": "DONE"}',
            },
        },
        {"type": "item.completed", "item": {"type": "agent_message", "text": "DONE"}},
        {"type": "item.started", "item": {"type": "command_execution"}},
    ],
)
def test_completion_requires_a_successful_decision_call(record):
    records = [command("apply --config task.yaml", selection("synthesis")), record]
    assert not completion_checks(records)[0]["done"]


def test_command_results_do_not_require_literal_verbs_in_the_shell_source():
    records = [
        command('"$verb" --config task.yaml', selection("synthesis")),
        command('"$verb" --workspace /work', {"action": "DONE"}),
        command(
            "$(cat dispatch-args.txt)",
            {"ok": True, "workdir": "/work/run2", "rule": "synthesis", "run": 2},
        ),
    ]
    assert not completion_checks(records)[0]["done"]
