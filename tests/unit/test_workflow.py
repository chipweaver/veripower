"""Composition and lifecycle checks against the shipped engine and CLI.

Stage deliveries are synthetic and use the existing stage schemas and publisher.
The expected relationships come from the stage audit, not the closure under test.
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
from test_kernel_cli import STAGE_FILES, STAGE_SPECIFIC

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
STAGES = tuple(EXPECTED)
GOALS = [
    goals for size in range(1, len(STAGES) + 1) for goals in combinations(STAGES, size)
]

# Materials with different consumer sets, independently audited against stage inputs.
REWORK_MATERIALS = {
    "specification": ("design.md", {"simulation-plan", "rtl-design", "power-analysis"}),
    "simulation-plan": ("verification-plan.md", {"simulation"}),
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
    for failed in STAGES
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
        stage, workdir = execution["rule"], Path(execution["workdir"])
        files = {**STAGE_FILES[stage], "probe.txt": stage}
        for relative, content in files.items():
            path = workdir / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists():
                path.write_text(content)
        for relative, content in (edits or {}).items():
            (workdir / relative).write_text(content)
        specific = dict(STAGE_SPECIFIC[stage])
        if fail:
            specific["fail_reason"] = "Synthetic engineering finding"
        if owner:
            specific["fix_owner"] = owner
        (workdir / "result.json").write_text(
            json.dumps(
                {
                    "stage": stage,
                    "produced_at": datetime.now(timezone.utc).isoformat(),
                    "status": "fail" if fail else "pass",
                    "stage_specific": specific,
                    "artifacts": [{"path": name} for name in files],
                }
            )
        )

    def collect(self, execution, verdict="pass"):
        stage, run = execution["rule"], execution["run"]
        assert self.decide(wake=f"{stage}:{run}") == {
            "action": "REAP",
            "rule": stage,
            "run": run,
        }
        result = (
            self.call("reap", "--rule", stage, "--run", str(run))
            if self.cli
            else kernel.cmd_reap(self.workspace, stage, run)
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


def test_all_stage_relationships_match_the_audited_consumers():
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
def test_every_target_combination_uses_only_necessary_stages(tmp_path, goals):
    flow = Flow(tmp_path / "module")
    registry = dict(rules.RULES)
    flow.configure(goals)
    opened = flow.drive()
    expected = set().union(*(EXPECTED[name] for name in goals))
    assert set(opened) == expected and len(opened) == len(expected)
    status = kernel.cmd_status(flow.workspace)
    assert status["targets"] == sorted(goals)
    assert set(status["required"]) == expected
    assert set(status["stages"]) == set(STAGES)
    assert rules.RULES == registry


@pytest.mark.parametrize("first", STAGES)
@pytest.mark.parametrize("second", STAGES)
def test_completed_target_changes_reuse_evidence(tmp_path, first, second):
    flow = Flow(tmp_path / "module")
    flow.configure([first])
    flow.drive()
    flow.configure([second])
    assert set(flow.drive()) == EXPECTED[second] - EXPECTED[first]


@pytest.mark.parametrize("graph", range(12))
def test_generated_dependency_and_check_graphs(tmp_path, monkeypatch, graph):
    rng = random.Random(20261127 + graph)
    order = rng.sample(list(STAGES), len(STAGES))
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
        [*[(n,) for n in STAGES], STAGES, tuple(rng.sample(list(STAGES), 3))]
    ):
        flow = Flow(tmp_path / f"module-{index}")
        flow.configure(goals)
        opened = flow.drive(lambda pending: rng.randrange(len(pending)))
        assert set(opened) == set().union(*(expected[n] for n in goals))
        assert len(opened) == len(set(opened))
        if goals == STAGES:
            failure_candidates = [name for name in order if data_parents[name]]
            failed = rng.choice(failure_candidates or order)
            owners = data_ancestors(failed, data_parents)
            owner = rng.choice(sorted(owners)) if owners else failed
            for revision, rewritten in enumerate(
                [set(), set(STAGES), {name for name in STAGES if rng.random() < 0.5}]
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
                    for cell in kernel.cmd_status(flow.workspace)["stages"].values()
                )


@pytest.mark.parametrize("failed,owner", REPAIR_CASES)
@pytest.mark.parametrize("changed", [False, True])
def test_every_repair_owner_preserves_revalidation_and_evidence_reuse(
    tmp_path, failed, owner, changed
):
    flow = Flow(tmp_path / "module")
    flow.configure(STAGES)
    flow.drive()
    assert kernel.cmd_signoff(flow.workspace, "fixture", "synthetic full evidence")[
        "ok"
    ]
    flow.configure([failed])
    stage_root = flow.root.joinpath(*rules.RULES[failed].workdir_root)
    (stage_root / "probe.txt").write_text("A finding requires a fresh assessment")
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
    assert flow.configure([name for name in STAGES if name != failed])["ok"] is False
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
    assert all(state == "valid" for state in status["stages"].values())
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
    assert flow.call("status")["stages"]["simulation"] == "missing"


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


@pytest.mark.parametrize("target", STAGES)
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
    "goals", [(name,) for name in STAGES] + [("simulation", "synthesis")]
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
    flow.configure(STAGES)
    flow.drive()
    flow.configure([failed])
    (flow.root.joinpath(*rules.RULES[failed].workdir_root) / "probe.txt").write_text(
        "finding"
    )
    assessment = flow.launch(flow.decide())
    flow.finish(assessment, fail=True, owner=owner)
    # Adopt a goal that does not itself ask for the failed stage (except spec self-failure).
    assert flow.configure(["specification"])["ok"]
    assert failed in facts.required_stages(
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
        for n in STAGES
    )
    assert kernel.cmd_signoff(flow.workspace, "exploration", "current evidence")["ok"]
    assert kernel.cmd_status(flow.workspace)["signed_off"]


def test_new_publications_propagate_after_repeated_goal_changes(tmp_path):
    flow = Flow(tmp_path / "workspace")
    flow.configure(STAGES)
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


def test_consumed_version_is_from_dispatch_not_the_order_of_collection(tmp_path):
    flow = Flow(tmp_path / "workspace")
    flow.configure(STAGES)
    flow.drive()
    consumer = kernel.cmd_dispatch(flow.workspace, "simulation", None)
    producer = kernel.cmd_dispatch(flow.workspace, "rtl-design", None)
    assert consumer["ok"] and producer["ok"]
    flow.finish(producer, edits={"src/top.v": "module top; wire revised; endmodule"})
    flow.finish(consumer)  # Its proof still records the input taken at dispatch.
    assert flow.configure(["specification"])["ok"]
    assert "simulation" in facts.required_stages(
        flow.workspace, store.read_events(flow.workspace)
    )
    assert set(flow.drive()) == {"lint-cdc", "synthesis", "simulation"}


@pytest.mark.parametrize("graph", range(12))
def test_generated_goal_changes_preserve_actual_propagation(
    tmp_path, monkeypatch, graph
):
    rng = random.Random(20261201 + graph)
    order = rng.sample(list(STAGES), len(STAGES))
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
    flow.configure(STAGES)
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
    assert flow.configure(rng.sample(list(STAGES), 2))["ok"]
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
        assert flow.configure(rng.sample(list(STAGES), 2))["ok"]
    assert set(opened) == affected
    assert len(opened) == len(affected)
    assert all(
        facts.proof_valid(flow.workspace, store.read_events(flow.workspace), n)
        for n in STAGES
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
    flow.configure(STAGES)
    flow.drive()
    material, affected = REWORK_MATERIALS[owner]
    execution = kernel.cmd_dispatch(flow.workspace, owner, None)
    flow.finish(execution, edits={material: "published material revision"})
    execution = kernel.cmd_dispatch(flow.workspace, consumer, None)
    assert execution["ok"], execution
    flow.collect(execution, "blocked")
    assert flow.configure(["specification"])["ok"]
    assert consumer in facts.required_stages(
        flow.workspace, store.read_events(flow.workspace)
    )
    assert set(flow.drive()) == affected


@pytest.mark.parametrize("stage", STAGES)
def test_first_blocked_attempt_does_not_create_a_permanent_new_goal(tmp_path, stage):
    flow = Flow(tmp_path / "workspace")
    flow.configure([stage])
    for _ in range(20):
        action = flow.decide()
        assert action["action"] == "DISPATCH"
        execution = flow.launch(action)
        if execution["rule"] == stage:
            flow.collect(execution, "blocked")
            break
        flow.finish(execution)
    assert flow.configure(["specification"])["ok"]
    assert flow.drive() == (["specification"] if stage == "specification" else [])


@pytest.mark.parametrize("stage", STAGES)
@pytest.mark.parametrize("last_assessment", ["pass", "fail"])
@pytest.mark.parametrize("selected", [False, True])
def test_historical_assessment_is_not_current_evidence(
    tmp_path, stage, last_assessment, selected
):
    flow = Flow(tmp_path / "workspace")
    flow.configure(STAGES)
    flow.drive()
    assert kernel.cmd_signoff(flow.workspace, "review", "baseline evidence")["ok"]
    if last_assessment == "fail":
        execution = kernel.cmd_dispatch(flow.workspace, stage, None)
        assert execution["ok"]
        flow.finish(execution, fail=True, owner=stage)
    execution = kernel.cmd_dispatch(flow.workspace, stage, None)
    assert execution["ok"]
    flow.collect(execution, "blocked")
    goals = (
        [stage]
        if selected
        else ["simulation-plan" if stage == "specification" else "specification"]
    )
    assert flow.configure(goals)["ok"]
    events = store.read_events(flow.workspace)
    required = facts.required_stages(flow.workspace, events)
    needed = last_assessment == "fail" or stage in EXPECTED[goals[0]]
    assert (stage in required) == needed
    assert not facts.proof_valid(flow.workspace, events, stage)
    assert facts.projection(flow.workspace, events)[stage] == "blocked"
    before = (flow.root / "events.jsonl").read_bytes()
    action = flow.decide(closing=True)
    assert (flow.root / "events.jsonl").read_bytes() == before
    if needed:
        assert action["action"] == "DISPATCH" and action["rule"] == stage
        assert not kernel.cmd_signoff(flow.workspace, "review", "blocked evidence")[
            "ok"
        ]
        assert not facts.signed_off(flow.workspace, events)
    else:
        assert action["action"] == "DONE"
        accepted = kernel.cmd_signoff(flow.workspace, "review", "valid selected scope")
        assert accepted["ok"]
        assert stage not in {row["proof"] for row in accepted["basis"]}


@pytest.mark.parametrize(
    "failed,owner",
    [(failed, owner) for failed, owner in REPAIR_CASES if failed != owner],
)
def test_new_repair_attribution_survives_a_blocked_recheck(tmp_path, failed, owner):
    flow = Flow(tmp_path / "workspace")
    flow.configure(STAGES)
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
def test_recollecting_a_repair_run_resumes_the_failed_stage(tmp_path, failed, owner):
    flow = Flow(tmp_path / "workspace")
    flow.configure(STAGES)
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
    assert all(facts.proof_valid(flow.workspace, events, stage) for stage in STAGES)
