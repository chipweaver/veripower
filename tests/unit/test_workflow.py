"""Composition and lifecycle checks against the shipped engine and CLI.

Task deliveries are synthetic and use the existing task schemas and publisher.
The expected relationships come from the task audit, not the closure under test.
"""

from __future__ import annotations

import json
import random
import subprocess
import sys
from dataclasses import replace
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

import pytest
import yaml
from test_kernel_cli import TASK_FILES, TASK_SPECIFIC

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "framework/scripts"))
import facts  # noqa: E402
import kernel  # noqa: E402
import rules  # noqa: E402
import store  # noqa: E402

DIRECT = {
    "specification": set(),
    "simulation-plan": {"specification"},
    "rtl-design": {"specification"},
    "lint-cdc": {"specification", "rtl-design"},
    "synthesis": {"specification", "rtl-design"},
    "timing-analysis": {"specification", "synthesis"},
    "simulation": {"specification", "simulation-plan", "rtl-design"},
    "power-analysis": {"specification", "simulation", "synthesis"},
    "simulation-triage": {
        "specification",
        "simulation-plan",
        "rtl-design",
        "simulation",
    },
}
EXPECTED = {
    "specification": {"specification"},
    "simulation-plan": {"specification", "simulation-plan"},
    "rtl-design": {"specification", "rtl-design"},
    "lint-cdc": {"specification", "rtl-design", "lint-cdc"},
    "synthesis": {"specification", "rtl-design", "lint-cdc", "synthesis"},
    "timing-analysis": {
        "specification",
        "rtl-design",
        "lint-cdc",
        "synthesis",
        "timing-analysis",
    },
    "simulation": {"specification", "simulation-plan", "rtl-design", "simulation"},
    "power-analysis": {
        "specification",
        "simulation-plan",
        "rtl-design",
        "lint-cdc",
        "synthesis",
        "simulation",
        "power-analysis",
    },
}
TASKS = tuple(EXPECTED)
GOALS = [
    goals for size in range(1, len(TASKS) + 1) for goals in combinations(TASKS, size)
]

# Materials with different consumer sets, independently audited against task inputs.
REWORK_MATERIALS = {
    "specification": ("design.md", {"simulation-plan", "rtl-design", "power-analysis"}),
    "simulation-plan": ("plan/verification-plan.md", {"simulation"}),
    "rtl-design": ("src/top.v", {"lint-cdc", "synthesis", "simulation"}),
    "lint-cdc": ("lint-report.txt", set()),
    "synthesis": ("out/top_syn.v", {"timing-analysis", "power-analysis"}),
    "timing-analysis": ("timing-report.txt", set()),
    "simulation": ("tb/uvm/dummy.sv", {"power-analysis"}),
    "power-analysis": ("reports_ptpx/run1/power_hier.rpt", set()),
}


def data_ancestors(name, parents):
    ancestors, pending = set(), list(parents[name])
    while pending:
        parent = pending.pop()
        if parent not in ancestors:
            ancestors.add(parent)
            pending.extend(parents[parent])
    return ancestors


REPAIR_CASES = [
    (failed, owner)
    for failed in TASKS
    for owner in sorted({failed} | data_ancestors(failed, DIRECT))
]


class Flow:
    def __init__(self, root, *, cli=False):
        self.root = Path(root)
        (self.root / "intent").mkdir(parents=True)
        (self.root / "intent/brainstorm.md").write_text(
            "Synthetic workflow test intent"
        )
        self.workspace = str(self.root)
        self.cli = cli
        self.config = self.root / "selection.yaml"

    def call(self, verb, *args):
        process = subprocess.run(
            [
                sys.executable,
                str(ROOT / "framework/scripts/kernel.py"),
                verb,
                *([] if verb == "apply" else ["--workspace", self.workspace]),
                *args,
            ],
            cwd=self.root,
            text=True,
            capture_output=True,
        )
        assert process.returncode == 0, process.stderr
        return json.loads(process.stdout)

    def decide(self, **flags):
        if not self.cli:
            return kernel.cmd_decide(self.workspace, **flags)
        args = []
        if flags.get("wake"):
            args += ["--wake", flags["wake"]]
        if flags.get("closing"):
            args += ["--closing"]
        return self.call("decide", *args)

    def apply(self):
        if self.cli:
            return self.call("apply", "--config", str(self.config))
        return kernel.cmd_apply(self.config)

    def configure(self, goals):
        self.config.write_text(
            yaml.safe_dump({"workspace": str(self.root), "targets": list(goals)})
        )
        return self.apply()

    def launch(self, action):
        assert action["action"] == "DISPATCH", action
        if self.cli:
            process = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "framework/scripts/kernel.py"),
                    *action["dispatch_args"],
                ],
                text=True,
                capture_output=True,
            )
            assert process.returncode == 0, process.stderr
            execution = json.loads(process.stdout)
        else:
            execution = kernel.cmd_dispatch(
                self.workspace,
                action["rule"],
                action.get("diagnosis_refs"),
                action.get("params"),
                action.get("caused_by"),
            )
        assert execution["ok"], execution
        return execution

    def finish(self, execution, *, fail=False, owner=None, edits=None):
        self.write_result(execution, fail=fail, owner=owner, edits=edits)
        self.collect(execution, "fail" if fail else "pass")

    def write_result(self, execution, *, fail=False, owner=None, edits=None):
        """Prepare a synthetic delivery independently of its collection."""
        task, workdir = execution["rule"], Path(execution["workdir"])
        files = {**TASK_FILES[task], "probe.txt": task}
        for relative, content in files.items():
            path = workdir / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists():
                path.write_text(content)
        for relative, content in (edits or {}).items():
            (workdir / relative).write_text(content)
        specific = dict(TASK_SPECIFIC[task])
        if fail:
            specific["fail_reason"] = "Synthetic engineering finding"
        if owner:
            specific["fix_owner"] = owner
        (workdir / "result.json").write_text(
            json.dumps(
                {
                    "task": task,
                    "produced_at": datetime.now(timezone.utc).isoformat(),
                    "status": "fail" if fail else "pass",
                    "task_specific": specific,
                    "artifacts": [{"path": name} for name in files],
                }
            )
        )

    def collect(self, execution, verdict="pass"):
        task, run = execution["rule"], execution["run"]
        assert self.decide(wake=f"{task}:{run}") == {
            "action": "REAP",
            "rule": task,
            "run": run,
        }
        result = (
            self.call("reap", "--rule", task, "--run", str(run))
            if self.cli
            else kernel.cmd_reap(self.workspace, task, run)
        )
        assert result["ok"] and result["verdict"] == verdict, result

    def drive(self, chooser=lambda pending: 0, *, edits=None):
        opened, pending = [], []
        for _ in range(128):
            action = self.decide()
            if action["action"] == "DISPATCH":
                opened.append(action["rule"])
                pending.append(self.launch(action))
            elif action["action"] == "YIELD":
                assert pending, action
                execution = pending.pop(chooser(pending))
                self.finish(execution, edits=edits(execution) if edits else None)
            elif action["action"] == "DONE":
                assert not pending
                return opened
            else:
                raise AssertionError(action)
        raise AssertionError("synthetic acyclic flow did not converge")


def test_all_task_relationships_match_the_audited_consumers():
    assert set(DIRECT) == set(rules.RULES)
    for name, parents in DIRECT.items():
        assert rules.input_producers(name) == parents, name
        assert set(rules.RULES[name].requires) == (
            {"lint-cdc"} if name == "synthesis" else set()
        )
        assert rules.RULES[name].triage == (
            "simulation-triage" if name == "simulation" else None
        )
        ancestors, pending = set(), list(parents)
        while pending:
            parent = pending.pop()
            if parent not in ancestors:
                ancestors.add(parent)
                pending.extend(DIRECT[parent])
        assert rules.repair_owners(name) == {name} | ancestors
    assert rules.ADVISORY_ORDER == {"power-analysis": ("timing-analysis",)}


@pytest.mark.parametrize("goals", GOALS)
def test_every_target_combination_uses_only_necessary_tasks(tmp_path, goals):
    flow = Flow(tmp_path / "module")
    registry = dict(rules.RULES)
    flow.configure(goals)
    opened = flow.drive()
    expected = set().union(*(EXPECTED[name] for name in goals))
    assert set(opened) == expected and len(opened) == len(expected)
    status = kernel.cmd_status(flow.workspace)
    assert status["targets"] == sorted(goals)
    assert set(status["required"]) == expected
    assert set(status["tasks"]) == set(TASKS)
    assert rules.RULES == registry


@pytest.mark.parametrize("first", TASKS)
@pytest.mark.parametrize("second", TASKS)
def test_completed_target_changes_reuse_evidence(tmp_path, first, second):
    flow = Flow(tmp_path / "module")
    flow.configure([first])
    flow.drive()
    flow.configure([second])
    assert set(flow.drive()) == EXPECTED[second] - EXPECTED[first]


@pytest.mark.parametrize("graph", range(12))
def test_generated_dependency_and_check_graphs(tmp_path, monkeypatch, graph):
    rng = random.Random(20261127 + graph)
    order = rng.sample(list(TASKS), len(TASKS))
    monkeypatch.setattr(rules, "ADVISORY_ORDER", {})
    expected, data_parents = {}, {}
    for index, name in enumerate(order):
        parents = {p for p in order[:index] if rng.random() < 0.25}
        checks = {p for p in order[:index] if p not in parents and rng.random() < 0.2}
        data_parents[name] = parents
        rule = rules.RULES[name]
        monkeypatch.setitem(
            rules.RULES,
            name,
            replace(
                rule,
                inputs={
                    "intent": ("intent",),
                    **{
                        p: ("/".join(rules.RULES[p].workdir_root) + "/probe.txt",)
                        for p in parents
                    },
                },
                requires=tuple(checks),
            ),
        )
        expected[name] = {name}.union(*(expected[p] for p in parents | checks))
    for index, goals in enumerate(
        [*[(n,) for n in TASKS], TASKS, tuple(rng.sample(list(TASKS), 3))]
    ):
        flow = Flow(tmp_path / f"module-{index}")
        flow.configure(goals)
        opened = flow.drive(lambda pending: rng.randrange(len(pending)))
        assert set(opened) == set().union(*(expected[n] for n in goals))
        assert len(opened) == len(set(opened))
        if goals == TASKS:
            failure_candidates = [name for name in order if data_parents[name]]
            failed = rng.choice(failure_candidates or order)
            owners = data_ancestors(failed, data_parents)
            owner = rng.choice(sorted(owners)) if owners else failed
            for revision, rewritten in enumerate(
                [set(), set(TASKS), {name for name in TASKS if rng.random() < 0.5}]
            ):
                execution = kernel.cmd_dispatch(flow.workspace, failed, None)
                assert execution["ok"]
                flow.finish(execution, fail=True, owner=owner)
                repair = flow.decide()
                assert repair["rule"] == owner
                flow.finish(
                    flow.launch(repair),
                    edits={"probe.txt": f"revised graph {graph}, round {revision}"},
                )
                affected = {failed} if owner != failed else set()
                changed = {owner}
                for name in order:
                    if name == owner:
                        continue
                    if data_parents[name] & changed:
                        affected.add(name)
                    if name in affected and name in rewritten:
                        changed.add(name)
                opened = flow.drive(
                    lambda pending: rng.randrange(len(pending)),
                    edits=lambda run: (
                        {"probe.txt": f"new {run['rule']} output {graph}/{revision}"}
                        if run["rule"] in rewritten
                        else None
                    ),
                )
                assert set(opened) == affected
                assert len(opened) == len(set(opened))
                assert all(
                    cell == "valid"
                    for cell in kernel.cmd_status(flow.workspace)["tasks"].values()
                )


@pytest.mark.parametrize("failed,owner", REPAIR_CASES)
@pytest.mark.parametrize("changed", [False, True])
def test_every_repair_owner_preserves_revalidation_and_evidence_reuse(
    tmp_path, failed, owner, changed
):
    flow = Flow(tmp_path / "module")
    flow.configure(TASKS)
    flow.drive()
    assert kernel.cmd_signoff(flow.workspace, "fixture", "synthetic full evidence")[
        "ok"
    ]
    flow.configure([failed])
    task_root = flow.root.joinpath(*rules.RULES[failed].workdir_root)
    (task_root / "probe.txt").write_text("A finding requires a fresh assessment")
    assessment = flow.launch(flow.decide())
    assert assessment["rule"] == failed
    flow.finish(assessment, fail=True, owner=owner)
    if owner != failed:
        assert facts.proof_valid(
            flow.workspace, store.read_events(flow.workspace), owner
        )
    action = flow.decide()
    assert action["rule"] == owner
    assert action["caused_by"] == [[failed, assessment["run"]]]
    repair = flow.launch(action)
    assert flow.decide()["action"] == "YIELD"
    assert not kernel.cmd_signoff(flow.workspace, "fixture", "repair still running")[
        "ok"
    ]
    assert flow.configure([name for name in TASKS if name != failed])["ok"] is False
    # Restore the declared goal file after the refused update; the saved goal is fixed.
    assert flow.configure([failed])["ok"]
    material, consumers = REWORK_MATERIALS[owner]
    flow.finish(repair, edits={material: "Revised material"} if changed else None)
    expected = set(consumers) if changed else set()
    if owner != failed:
        expected.add(failed)
    opened = flow.drive()
    assert set(opened) == expected and len(opened) == len(expected)
    status = kernel.cmd_status(flow.workspace)
    assert status["targets"] == [failed]
    expected_scope = set().union(
        *(EXPECTED[name] for name in {failed, owner} | expected)
    )
    assert set(status["required"]) == expected_scope
    assert all(state == "valid" for state in status["tasks"].values())
    assert not status["signed_off"]
    assert kernel.cmd_signoff(flow.workspace, "fixture", "revised synthetic evidence")[
        "ok"
    ]


@pytest.mark.parametrize("annotation_only", [True, False])
def test_new_work_revalidates_only_actually_changed_consumers(
    tmp_path, annotation_only
):
    flow = Flow(tmp_path / "module")
    flow.configure(["simulation"])
    flow.drive()
    flow.configure(["timing-analysis"])
    while (action := flow.decide())["rule"] != "timing-analysis":
        flow.finish(flow.launch(action))
    flow.finish(flow.launch(action), fail=True, owner="rtl-design")
    action = flow.decide()
    assert action["rule"] == "rtl-design"
    edits = (
        {"constraint-annotations.json": '{"revised":true}'}
        if annotation_only
        else {"src/top.v": "module top; wire revised; endmodule"}
    )
    flow.finish(flow.launch(action), edits=edits)
    assert ("simulation" in flow.drive()) != annotation_only
    assert kernel.cmd_status(flow.workspace)["targets"] == ["timing-analysis"]


def test_shared_failure_owner_and_parallel_reverification(tmp_path):
    flow = Flow(tmp_path / "module")
    flow.configure(["lint-cdc", "simulation"])
    pending = []
    while len(pending) < 2:
        execution = flow.launch(flow.decide())
        if execution["rule"] in {"lint-cdc", "simulation"}:
            pending.append(execution)
        else:
            flow.finish(execution)
    assert {e["rule"] for e in facts.in_flight(store.read_events(flow.workspace))} == {
        "lint-cdc",
        "simulation",
    }
    for execution in reversed(pending):
        flow.finish(execution, fail=True, owner="rtl-design")
    action = flow.decide()
    assert action["rule"] == "rtl-design" and len(action["caused_by"]) == 2
    flow.finish(
        flow.launch(action), edits={"src/top.v": "module top; wire fixed; endmodule"}
    )
    assert set(flow.drive()) == {"lint-cdc", "simulation"}


def test_real_cli_configuration_snapshot_fixed_targets_and_retarget(tmp_path):
    flow = Flow(tmp_path / "design project" / "module", cli=True)
    assert flow.configure(["synthesis"]) == {
        "ok": True,
        "workspace": str(flow.root),
        "targets": ["synthesis"],
    }
    assert [e["type"] for e in store.read_events(flow.workspace)] == ["workflow"]
    execution = flow.launch(flow.decide())
    before = store.read_events(flow.workspace)
    assert flow.configure(["simulation"])["ok"] is False
    assert store.read_events(flow.workspace) == before
    flow.config.unlink()
    assert flow.decide()["action"] == "YIELD"
    flow.finish(execution)
    assert set(flow.drive()) == {"rtl-design", "lint-cdc", "synthesis"}
    status = flow.call("status")
    assert (
        status["targets"] == ["synthesis"]
        and set(status["required"]) == EXPECTED["synthesis"]
    )
    flow.configure(["timing-analysis"])
    assert flow.drive() == ["timing-analysis"]
    assert flow.call("status")["tasks"]["simulation"] == "missing"


def test_real_cli_acceptance_scope_and_uncollected_work(tmp_path):
    flow = Flow(tmp_path / "module", cli=True)
    flow.configure(["simulation"])
    flow.drive()
    assert flow.call(
        "signoff",
        "--provenance",
        "fixture delegation",
        "--reason",
        "synthetic evidence",
    )["ok"]
    assert set(store.read_events(flow.workspace)[-1]) == {
        "ts",
        "type",
        "provenance",
        "reason",
    }
    assert flow.call("status")["signed_off"]
    flow.configure(["synthesis"])
    assert not flow.call("status")["signed_off"]
    flow.drive()
    assert not flow.call("status")["signed_off"]
    assert flow.call(
        "signoff", "--provenance", "fixture delegation", "--reason", "extended scope"
    )["ok"]
    execution = flow.call("dispatch", "--rule", "simulation")
    assert not flow.call("signoff", "--provenance", "fixture", "--reason", "too early")[
        "ok"
    ]
    assert flow.configure(["specification"])["ok"] is False
    flow.finish(execution)
    flow.drive()
    assert "simulation" in flow.call("status")["required"]


def test_no_implicit_full_pipeline_and_standalone_collection(tmp_path):
    flow = Flow(tmp_path / "module", cli=True)
    assert flow.decide()["action"] == "ESCALATE"
    status = flow.call("status")
    assert status["targets"] is None and status["required"] == []
    execution = flow.call("dispatch", "--rule", "specification")
    flow.collect(execution, "blocked")
    assert flow.decide()["action"] == "ESCALATE"


@pytest.mark.parametrize("target", TASKS)
def test_selection_after_source_revision_uses_current_evidence(tmp_path, target):
    flow = Flow(tmp_path / "module")
    flow.configure(["synthesis"])
    flow.drive()
    intent = flow.root / "intent/brainstorm.md"
    intent.chmod(intent.stat().st_mode | 0o200)
    intent.write_text("Revised task source")
    assert flow.configure([target])["ok"]
    assert flow.decide()["action"] == "DISPATCH"
    assert set(flow.drive()) == EXPECTED[target]


def test_old_available_result_is_not_implicitly_accepted_by_a_narrower_task(tmp_path):
    flow = Flow(tmp_path / "module")
    flow.configure(["timing-analysis"])
    flow.drive()
    flow.configure(["synthesis"])
    assert flow.drive() == []
    assert kernel.cmd_signoff(flow.workspace, "fixture delegation", "synthesis only")[
        "ok"
    ]
    flow.configure(["timing-analysis"])
    assert flow.drive() == []
    assert not facts.signed_off(flow.workspace, store.read_events(flow.workspace))


@pytest.mark.parametrize(
    "document",
    [
        None,
        {},
        [],
        {"targets": []},
        {"targets": "synthesis"},
        {"targets": [False]},
        {"targets": ["missing"]},
        {"targets": ["simulation-triage"]},
        {"workspace": ".", "targets": ["simulation"], "extra": True},
    ],
)
def test_invalid_configuration_never_adopts_a_partial_goal(tmp_path, document):
    flow = Flow(tmp_path / "module")
    flow.config.write_text(
        yaml.safe_dump(
            {"workspace": str(flow.root), **document}
            if isinstance(document, dict)
            else document
        )
    )
    reply = flow.apply()
    assert reply["ok"] is False
    assert not store.read_events(flow.workspace)


def test_same_active_configuration_is_idempotent_and_no_global_module_state(tmp_path):
    first, second = Flow(tmp_path / "first"), Flow(tmp_path / "second")
    first.configure(["synthesis"])
    second.configure(["simulation"])
    execution = first.launch(first.decide())
    before = store.read_events(first.workspace)
    assert first.configure(["synthesis", "synthesis"])["ok"]
    assert store.read_events(first.workspace) == before
    first.finish(execution)
    first.drive()
    second.drive()
    assert kernel.cmd_status(first.workspace)["targets"] == ["synthesis"]
    assert kernel.cmd_status(second.workspace)["targets"] == ["simulation"]


@pytest.mark.parametrize(
    "goals", [(name,) for name in TASKS] + [("simulation", "synthesis")]
)
def test_reapplying_completed_configuration_preserves_history_and_acceptance(
    tmp_path, goals
):
    flow = Flow(tmp_path / "module")
    flow.configure(goals)
    flow.drive()
    assert kernel.cmd_signoff(flow.workspace, "fixture", "synthetic acceptance")["ok"]
    before = store.read_events(flow.workspace)
    assert flow.configure([*reversed(goals), goals[0]]) == {
        "ok": True,
        "workspace": str(flow.root),
        "targets": sorted(goals),
    }
    assert flow.decide()["action"] == "DONE"
    assert store.read_events(flow.workspace) == before
    assert kernel.cmd_status(flow.workspace)["signed_off"]


@pytest.mark.parametrize("cli", [False, True])
def test_same_configuration_does_not_restart_work_but_changed_evidence_does(
    tmp_path, cli
):
    flow = Flow(tmp_path / "module", cli=cli)
    flow.configure(["specification"])
    flow.drive()
    before = store.read_events(flow.workspace)
    assert flow.apply()["ok"]
    assert flow.decide()["action"] == "DONE"
    assert store.read_events(flow.workspace) == before
    path = flow.root.joinpath(*rules.RULES["specification"].workdir_root, "design.md")
    path.write_text("Revised design material")
    assert flow.apply()["ok"]
    assert store.read_events(flow.workspace) == before
    assert flow.drive() == ["specification"]
    assert sum(e["type"] == "workflow" for e in store.read_events(flow.workspace)) == 1


def test_apply_does_not_select_work_or_record_completion(tmp_path, monkeypatch):
    flow = Flow(tmp_path / "module")

    def unexpected_decision(*args, **kwargs):
        pytest.fail("applying configuration must not select the next action")

    with monkeypatch.context() as patch:
        patch.setattr(kernel.schedule, "decide", unexpected_decision)
        assert flow.configure(["specification"])["ok"]
    assert [e["type"] for e in store.read_events(flow.workspace)] == ["workflow"]
    execution = kernel.cmd_dispatch(flow.workspace, "specification", None)
    flow.finish(execution)
    with monkeypatch.context() as patch:
        patch.setattr(kernel.schedule, "decide", unexpected_decision)
        assert flow.apply()["ok"]
    assert [e["type"] for e in store.read_events(flow.workspace)] == [
        "workflow",
        "dispatch",
        "outcome",
    ]


def test_first_configuration_waits_for_standalone_run_collection(tmp_path):
    flow = Flow(tmp_path / "module", cli=True)
    execution = flow.call("dispatch", "--rule", "specification")
    before = store.read_events(flow.workspace)
    assert flow.configure(["specification"])["ok"] is False
    assert store.read_events(flow.workspace) == before
    flow.finish(execution)
    assert flow.apply()["ok"]
    assert store.read_events(flow.workspace)[-1]["type"] == "workflow"
    assert flow.decide()["action"] == "DONE"


def test_decide_rejects_configuration_arguments_without_mutating_module(tmp_path):
    flow = Flow(tmp_path / "module", cli=True)
    flow.configure(["specification"])
    before = store.read_events(flow.workspace)
    process = subprocess.run(
        [
            sys.executable,
            str(ROOT / "framework/scripts/kernel.py"),
            "decide",
            "--workspace",
            flow.workspace,
            "--config",
            str(flow.config),
        ],
        text=True,
        capture_output=True,
    )
    assert process.returncode == 2
    assert "unrecognized arguments" in process.stderr
    assert store.read_events(flow.workspace) == before


def test_registry_membership_is_independent_of_execution_priority(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(rules, "FORWARD_PRIORITY", ["specification"])
    flow = Flow(tmp_path / "module")
    flow.configure(["power-analysis"])
    assert set(flow.drive()) == EXPECTED["power-analysis"]
    assert {row["proof"] for row in flow.decide(closing=True)["basis"]} == EXPECTED[
        "power-analysis"
    ]


@pytest.mark.parametrize("resolved", [True, False])
def test_diagnostic_repair_stays_on_the_original_failure(tmp_path, resolved):
    flow = Flow(tmp_path / "module")
    flow.configure(["simulation"])
    while (action := flow.decide())["rule"] != "simulation":
        flow.finish(flow.launch(action))
    failed = flow.launch(action)
    flow.finish(failed, fail=True)
    action = flow.decide()
    assert action["rule"] == "simulation-triage"
    assert action["params"] == {"sim_run": failed["run"]}
    diagnosis = flow.launch(action)
    payload = (
        {
            "findings": [
                {
                    "root_cause": "simulation",
                    "anchor": "tb/checker",
                    "reason": "synthetic local defect",
                }
            ]
        }
        if resolved
        else {"findings": [], "reason": "synthetic evidence gap"}
    )
    process = subprocess.run(
        [
            sys.executable,
            str(ROOT / "skills/simulation-triage/scripts/simtriage/__main__.py"),
            "finalize",
            "--workdir",
            diagnosis["workdir"],
            "--json-stdin",
        ],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
    )
    assert process.returncode == 0, process.stderr
    flow.collect(diagnosis)
    if not resolved:
        action = flow.decide()
        assert action["action"] == "ESCALATE"
        original = next(
            e
            for e in reversed(store.read_events(flow.workspace))
            if e["type"] == "diagnosis"
        )
        assert kernel.cmd_diagnose(
            flow.workspace,
            "resolved",
            "simulation",
            failed["run"],
            "simulation",
            "simulation",
            "fixture delegation",
            "synthetic evidence resolved",
            original["id"],
        )["ok"]
    assert flow.drive() == ["simulation"]


def test_completion_is_a_read_only_decision_not_an_adoption_prerequisite(tmp_path):
    flow = Flow(tmp_path / "workspace")
    flow.configure(["specification"])
    flow.finish(flow.launch(flow.decide()))
    # No decide(DONE) has happened between publication and adoption.
    events = store.read_events(flow.workspace)
    assert [e["type"] for e in events] == ["workflow", "dispatch", "outcome"]
    assert flow.configure(["simulation-plan"])["ok"]
    flow.drive()
    before = (flow.root / "events.jsonl").read_bytes()
    assert flow.decide()["action"] == "DONE"
    assert flow.decide()["action"] == "DONE"
    assert (flow.root / "events.jsonl").read_bytes() == before
    assert all(e["type"] != "workflow_done" for e in store.read_events(flow.workspace))


@pytest.mark.parametrize("failed,owner", REPAIR_CASES)
@pytest.mark.parametrize("changed", [False, True])
def test_switches_do_not_discard_failure_repair_or_change_impact(
    tmp_path, failed, owner, changed
):
    flow = Flow(tmp_path / "workspace")
    flow.configure(TASKS)
    flow.drive()
    flow.configure([failed])
    (flow.root.joinpath(*rules.RULES[failed].workdir_root) / "probe.txt").write_text(
        "finding"
    )
    assessment = flow.launch(flow.decide())
    flow.finish(assessment, fail=True, owner=owner)
    # Adopt a goal that does not itself ask for the failed task (except spec self-failure).
    assert flow.configure(["specification"])["ok"]
    assert failed in facts.required_tasks(
        flow.workspace, store.read_events(flow.workspace)
    )
    repair = flow.decide()
    assert repair["rule"] == owner
    assert repair["caused_by"] == [[failed, assessment["run"]]]
    execution = flow.launch(repair)
    assert not flow.configure(["power-analysis"])["ok"]
    material, consumers = REWORK_MATERIALS[owner]
    flow.finish(
        execution, edits={material: "published revised material"} if changed else None
    )
    # Change once more in the gap after the repair was published.
    assert flow.configure(["simulation-plan"])["ok"]
    expected = (set(consumers) if changed else set()) | (
        {failed} if owner != failed else set()
    )
    opened = flow.drive()
    assert set(opened) == expected
    assert len(opened) == len(expected)
    assert all(
        facts.proof_valid(flow.workspace, store.read_events(flow.workspace), n)
        for n in TASKS
    )
    assert kernel.cmd_signoff(flow.workspace, "exploration", "current evidence")["ok"]
    assert kernel.cmd_status(flow.workspace)["signed_off"]


def test_new_publications_propagate_after_repeated_goal_changes(tmp_path):
    flow = Flow(tmp_path / "workspace")
    flow.configure(TASKS)
    flow.drive()
    execution = kernel.cmd_dispatch(flow.workspace, "rtl-design", None)
    flow.finish(execution, edits={"src/top.v": "module top; wire revised; endmodule"})
    flow.configure(["specification"])
    opened = []
    for _ in range(20):
        action = flow.decide()
        if action["action"] == "DONE":
            break
        assert action["action"] == "DISPATCH"
        opened.append(action["rule"])
        edits = (
            {"out/top_syn.v": "module top; wire netlist_revision; endmodule"}
            if action["rule"] == "synthesis"
            else None
        )
        flow.finish(flow.launch(action), edits=edits)
        # Same goal choices are repeated while publication impact propagates.
        flow.configure(["simulation-plan"] if len(opened) % 2 else ["specification"])
    assert set(opened) == {
        "lint-cdc",
        "synthesis",
        "simulation",
        "timing-analysis",
        "power-analysis",
    }
    assert len(opened) == 5


def test_simulation_tracks_plan_files_without_tracking_reviews(tmp_path):
    f = Flow(tmp_path / "chip")
    f.configure(["simulation"])
    f.drive()
    for value, changed in [
        ("first", True),
        ("first", False),
        ("revised", True),
        (None, True),
    ]:
        plan = kernel.cmd_dispatch(f.workspace, "simulation-plan", None)
        f.write_result(plan)
        wd = Path(plan["workdir"])
        vectors = wd / "plan/vectors"
        if value is None:
            vectors.unlink()
        else:
            vectors.write_text(value)
        (wd / "plan-review").mkdir(exist_ok=True)
        (wd / "plan-review/findings.md").write_text(f"Reviewed run {plan['run']}")
        result = wd / "result.json"
        doc = json.loads(result.read_bytes())
        doc["artifacts"] = [{"path": p} for p in ("plan", "plan-review", "probe.txt")]
        result.write_text(json.dumps(doc))
        f.collect(plan)
        if not changed:
            assert f.decide()["action"] == "DONE"
            continue
        sim = f.launch(f.decide())
        assert sim["rule"] == "simulation"
        dispatch = json.loads((Path(sim["workdir"]) / "dispatch.json").read_bytes())
        assert dispatch["scope"] == ["Verification/simulation-plan/plan"]
        vectors = Path(dispatch["inputs"]["plan"]) / "plan/vectors"
        assert (vectors.read_text() if vectors.exists() else None) == value
        f.finish(sim)
    assert f.decide(closing=True)["action"] == "DONE"


@pytest.mark.parametrize("task", TASKS)
def test_rework_continues_from_products_across_a_blocked_attempt(tmp_path, task):
    f = Flow(tmp_path / "chip")
    f.configure([task])
    f.drive()
    blocked = kernel.cmd_dispatch(f.workspace, task, None)
    (Path(blocked["workdir"]) / "probe.txt").write_text("unfinished edit")
    f.collect(blocked, "blocked")
    retry = f.launch(f.decide())
    assert retry["rule"] == task
    wd = Path(retry["workdir"])
    assert (wd / "probe.txt").read_text() == task
    assert set(json.loads((wd / "dispatch.json").read_bytes())) == {"inputs"}
    assert not any(
        "/runs/" in path for path in store.read_events(f.workspace)[-1]["inputs"]
    )


def test_consumed_version_is_from_dispatch_not_the_order_of_collection(tmp_path):
    flow = Flow(tmp_path / "workspace")
    flow.configure(TASKS)
    flow.drive()
    consumer = kernel.cmd_dispatch(flow.workspace, "simulation", None)
    producer = kernel.cmd_dispatch(flow.workspace, "rtl-design", None)
    assert consumer["ok"] and producer["ok"]
    flow.finish(producer, edits={"src/top.v": "module top; wire revised; endmodule"})
    flow.finish(consumer)  # Its proof still records the input taken at dispatch.
    assert flow.configure(["specification"])["ok"]
    assert "simulation" in facts.required_tasks(
        flow.workspace, store.read_events(flow.workspace)
    )
    assert set(flow.drive()) == {"lint-cdc", "synthesis", "simulation"}


@pytest.mark.parametrize("graph", range(12))
def test_generated_goal_changes_preserve_actual_propagation(
    tmp_path, monkeypatch, graph
):
    rng = random.Random(20261201 + graph)
    order = rng.sample(list(TASKS), len(TASKS))
    parents = {}
    monkeypatch.setattr(rules, "ADVISORY_ORDER", {})
    for index, name in enumerate(order):
        parents[name] = {p for p in order[:index] if rng.random() < 0.35}
        checks = {
            p for p in order[:index] if p not in parents[name] and rng.random() < 0.3
        }
        monkeypatch.setitem(
            rules.RULES,
            name,
            replace(
                rules.RULES[name],
                inputs={
                    "intent": ("intent",),
                    **{
                        p: ("/".join(rules.RULES[p].workdir_root) + "/probe.txt",)
                        for p in parents[name]
                    },
                },
                requires=tuple(checks),
            ),
        )
    flow = Flow(tmp_path / "workspace")
    flow.configure(TASKS)
    flow.drive(lambda pending: rng.randrange(len(pending)))
    owner = rng.choice([n for n in order if any(n in ps for ps in parents.values())])
    execution = kernel.cmd_dispatch(flow.workspace, owner, None)
    flow.finish(execution, edits={"probe.txt": f"new producer {graph}"})
    rewritten = {n for n in order if rng.random() < 0.5}
    affected, changed = set(), {owner}
    for name in order:
        if name != owner and parents[name] & changed:
            affected.add(name)
            if name in rewritten:
                changed.add(name)
    assert flow.configure(rng.sample(list(TASKS), 2))["ok"]
    opened = []
    for _ in range(20):
        action = flow.decide()
        if action["action"] == "DONE":
            break
        assert action["action"] == "DISPATCH", action
        opened.append(action["rule"])
        flow.finish(
            flow.launch(action),
            edits={"probe.txt": f"propagated {action['rule']} {graph}"}
            if action["rule"] in rewritten
            else None,
        )
        assert flow.configure(rng.sample(list(TASKS), 2))["ok"]
    assert set(opened) == affected
    assert len(opened) == len(affected)
    assert all(
        facts.proof_valid(flow.workspace, store.read_events(flow.workspace), n)
        for n in TASKS
    )


@pytest.mark.parametrize(
    "owner,consumer",
    [
        ("rtl-design", "simulation"),
        ("simulation-plan", "simulation"),
        ("synthesis", "timing-analysis"),
        ("simulation", "power-analysis"),
        ("specification", "rtl-design"),
        ("specification", "simulation-plan"),
        ("specification", "power-analysis"),
    ],
)
def test_blocked_consumer_still_owes_revalidation_of_a_published_change(
    tmp_path, owner, consumer
):
    flow = Flow(tmp_path / "workspace")
    flow.configure(TASKS)
    flow.drive()
    material, affected = REWORK_MATERIALS[owner]
    execution = kernel.cmd_dispatch(flow.workspace, owner, None)
    flow.finish(execution, edits={material: "published material revision"})
    execution = kernel.cmd_dispatch(flow.workspace, consumer, None)
    assert execution["ok"], execution
    flow.collect(execution, "blocked")
    assert flow.configure(["specification"])["ok"]
    assert consumer in facts.required_tasks(
        flow.workspace, store.read_events(flow.workspace)
    )
    assert set(flow.drive()) == affected


@pytest.mark.parametrize("task", TASKS)
def test_first_blocked_attempt_does_not_create_a_permanent_new_goal(tmp_path, task):
    flow = Flow(tmp_path / "workspace")
    flow.configure([task])
    for _ in range(20):
        action = flow.decide()
        assert action["action"] == "DISPATCH"
        execution = flow.launch(action)
        if execution["rule"] == task:
            flow.collect(execution, "blocked")
            break
        flow.finish(execution)
    assert flow.configure(["specification"])["ok"]
    assert flow.drive() == (["specification"] if task == "specification" else [])


@pytest.mark.parametrize("task", TASKS)
@pytest.mark.parametrize("last_assessment", ["pass", "fail"])
@pytest.mark.parametrize("selected", [False, True])
def test_historical_assessment_is_not_current_evidence(
    tmp_path, task, last_assessment, selected
):
    flow = Flow(tmp_path / "workspace")
    flow.configure(TASKS)
    flow.drive()
    assert kernel.cmd_signoff(flow.workspace, "review", "baseline evidence")["ok"]
    if last_assessment == "fail":
        execution = kernel.cmd_dispatch(flow.workspace, task, None)
        assert execution["ok"]
        flow.finish(execution, fail=True, owner=task)
    execution = kernel.cmd_dispatch(flow.workspace, task, None)
    assert execution["ok"]
    flow.collect(execution, "blocked")
    goals = (
        [task]
        if selected
        else ["simulation-plan" if task == "specification" else "specification"]
    )
    assert flow.configure(goals)["ok"]
    events = store.read_events(flow.workspace)
    required = facts.required_tasks(flow.workspace, events)
    needed = last_assessment == "fail" or task in EXPECTED[goals[0]]
    assert (task in required) == needed
    assert not facts.proof_valid(flow.workspace, events, task)
    assert facts.projection(flow.workspace, events)[task] == "blocked"
    before = (flow.root / "events.jsonl").read_bytes()
    action = flow.decide(closing=True)
    assert (flow.root / "events.jsonl").read_bytes() == before
    if needed:
        assert action["action"] == "DISPATCH" and action["rule"] == task
        assert not kernel.cmd_signoff(flow.workspace, "review", "blocked evidence")[
            "ok"
        ]
        assert not facts.signed_off(flow.workspace, events)
    else:
        assert action["action"] == "DONE"
        accepted = kernel.cmd_signoff(flow.workspace, "review", "valid selected scope")
        assert accepted["ok"]
        assert task not in {row["proof"] for row in accepted["basis"]}


@pytest.mark.parametrize(
    "failed,owner",
    [(failed, owner) for failed, owner in REPAIR_CASES if failed != owner],
)
def test_new_repair_attribution_survives_a_blocked_recheck(tmp_path, failed, owner):
    flow = Flow(tmp_path / "workspace")
    flow.configure(TASKS)
    flow.drive()
    flow.configure([failed])
    assessment = kernel.cmd_dispatch(flow.workspace, failed, None)
    assert assessment["ok"]
    flow.finish(assessment, fail=True, owner=owner)
    action = flow.decide()
    assert action["rule"] == owner
    flow.finish(flow.launch(action))
    recheck = flow.launch(flow.decide())
    assert recheck["rule"] == failed
    flow.collect(recheck, "blocked")
    assert facts.proof_outcome(store.read_events(flow.workspace), failed) is None
    assert kernel.cmd_diagnose(
        flow.workspace,
        "confirmed-again",
        failed,
        assessment["run"],
        owner,
        owner,
        "fixture delegation",
        "Independent review requires another repair",
        None,
    )["ok"]
    assert facts.proof_valid(flow.workspace, store.read_events(flow.workspace), owner)
    action = flow.decide()
    assert action["rule"] == owner
    assert action["caused_by"] == [[failed, assessment["run"]]]
    assert action["diagnosis_refs"] == ["confirmed-again"]
    flow.finish(flow.launch(action))
    assert flow.drive() == [failed]


@pytest.mark.parametrize(
    "failed,owner",
    [(failed, owner) for failed, owner in REPAIR_CASES if failed != owner],
)
def test_recollecting_a_repair_run_resumes_the_failed_task(tmp_path, failed, owner):
    flow = Flow(tmp_path / "workspace")
    flow.configure(TASKS)
    flow.drive()
    flow.configure([failed])
    assessment = kernel.cmd_dispatch(flow.workspace, failed, None)
    assert assessment["ok"]
    flow.finish(assessment, fail=True, owner=owner)
    action = flow.decide()
    assert action["rule"] == owner
    repair = flow.launch(action)
    flow.collect(repair, "blocked")
    assert not facts.proof_valid(
        flow.workspace, store.read_events(flow.workspace), owner
    )
    assert flow.decide()["rule"] == owner
    flow.write_result(repair)
    collected = kernel.cmd_reap(flow.workspace, owner, repair["run"])
    assert collected["ok"] and collected["verdict"] == "pass"
    assert facts.proof_valid(flow.workspace, store.read_events(flow.workspace), owner)
    assert flow.drive() == [failed]
    events = store.read_events(flow.workspace)
    assert [
        e["verdict"]
        for e in events
        if e["type"] == "outcome" and e["rule"] == owner and e["run"] == repair["run"]
    ] == ["blocked", "pass"]
    assert all(facts.proof_valid(flow.workspace, events, task) for task in TASKS)


@pytest.mark.parametrize(
    "task,builds",
    [
        ("lint-cdc", ["spyglass_work/db/design.sdb"]),
        ("simulation", ["simv", "simv.daidir/model.so", "csrc/build.o"]),
        ("power-analysis", ["work/netlist.o"]),
    ],
)
def test_collection_retires_superseded_builds_only(tmp_path, task, builds):
    f = Flow(tmp_path / "chip")
    f.configure([task])
    f.drive()

    def prepare(run):
        for rel in builds + ["notes"]:
            p = run / rel
            p.parent.mkdir(exist_ok=True, parents=True)
            p.write_text("data")

    runs = f.root.joinpath(*rules.RULES[task].workdir_root) / "runs"
    old = runs / "1"
    prepare(old)
    failed = kernel.cmd_dispatch(f.workspace, task, None)
    f.finish(failed, fail=True, owner=task)
    assert all((old / b).exists() for b in builds)
    new = f.launch(f.decide())
    wd = Path(new["workdir"])
    prepare(wd)
    f.finish(new)
    assert not any((old / b).exists() for b in builds)
    assert (old / "notes").read_text() == "data"
    assert all((wd / b).exists() for b in builds)


def test_cleanup_waits_and_preserves_referenced_files(tmp_path):
    f = Flow(tmp_path / "chip")
    f.configure(["simulation", "lint-cdc"])
    f.drive()
    sim = kernel.cmd_dispatch(f.workspace, "simulation", None)
    lint = kernel.cmd_dispatch(f.workspace, "lint-cdc", None)
    old = Path(sim["workdir"]).parent / "1"
    (old / "simv").write_text("old")
    (old / "csrc").mkdir()
    (old / "csrc/helper").write_text("needed")
    keep = Path(lint["workdir"]) / "reference"
    keep.symlink_to(old / "csrc/helper")
    f.finish(sim)
    assert (old / "simv").exists()
    f.collect(lint, "blocked")
    assert not (old / "simv").exists()
    assert keep.read_text() == "needed"


def test_stale_pass_cannot_retire_an_old_build(tmp_path):
    f = Flow(tmp_path / "chip")
    f.configure(["simulation"])
    f.drive()
    sim = kernel.cmd_dispatch(f.workspace, "simulation", None)
    old = Path(sim["workdir"]).parent / "1/simv"
    old.write_text("old")
    rtl = kernel.cmd_dispatch(f.workspace, "rtl-design", None)
    f.finish(rtl, edits={"src/top.v": "module top; wire z; endmodule"})
    f.finish(sim)
    assert kernel.cmd_status(f.workspace)["tasks"]["simulation"] == "stale"
    assert old.read_text() == "old"


def test_cleanup_respects_declared_products(tmp_path):
    f = Flow(tmp_path / "chip")
    f.configure(["simulation"])
    f.drive()
    sim = kernel.cmd_dispatch(f.workspace, "simulation", None)
    wd = Path(sim["workdir"])
    (wd / "simv").write_text("explicit artifact")
    f.write_result(sim)
    result = wd / "result.json"
    doc = json.loads(result.read_bytes())
    doc["artifacts"].append({"path": "simv"})
    result.write_text(json.dumps(doc))
    f.collect(sim)
    f.finish(kernel.cmd_dispatch(f.workspace, "simulation", None))
    assert (wd / "simv").read_text() == "explicit artifact"
