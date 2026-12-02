import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "framework" / "scripts"))
import rules  # noqa: E402

SKILLS_DIR = ROOT / "skills"


def test_nine_tasks_eight_declared_proofs():
    assert len(rules.RULES) == 9
    assert len(rules.proof_tasks()) == 8
    assert "simulation-triage" not in rules.proof_tasks()
    assert set(rules.proof_tasks()) == {
        n for n, r in rules.RULES.items() if r.proof is not None
    }
    assert "simulation-triage" in rules.RULES
    assert rules.RULES["simulation-triage"].proof is None


def test_skill_dir_rule_bidirectional_coverage():
    # 缝五 measurable anchor: every task skill dir <-> a rule, both directions.
    # Excluded: brainstorm and env-precheck (pre-pipeline, own session) and design-flow
    # (the Orchestrator skill — it drives the kernel, it is not a scheduled rule).
    NON_RULE_SKILLS = {"brainstorm", "env-precheck", "design-flow"}
    skill_dirs = {
        p.name
        for p in SKILLS_DIR.iterdir()
        if (p / "SKILL.md").exists() and p.name not in NON_RULE_SKILLS
    }
    rule_skills = {r.skill for r in rules.RULES.values()}
    assert skill_dirs == rule_skills


def test_every_input_traces_to_a_producer_or_pipeline_input():
    for name, rule in rules.RULES.items():
        for globs in rule.inputs.values():
            for g in globs:
                if g in rules.PIPELINE_INPUTS:
                    continue
                assert rules.producer_of(g) is not None, (
                    f"{name}: input {g} has no producer"
                )


def test_declared_input_graph_is_acyclic_self_edges_excluded():
    # input_producers drops self-edges (in∩out inputs), so the derived graph is acyclic.
    graph = {n: rules.input_producers(n) for n in rules.RULES}
    assert_acyclic(graph)


def test_advisory_edges_reference_registered_rules_and_stay_acyclic():
    for consumer, prereqs in rules.ADVISORY_ORDER.items():
        assert consumer in rules.RULES
        for p in prereqs:
            assert p in rules.RULES
    graph = {
        n: rules.dependencies(n) | set(rules.ADVISORY_ORDER.get(n, ()))
        for n in rules.RULES
    }
    assert_acyclic(graph)


def test_required_checks_are_registered_conclusions_not_artifact_owners():
    for name, rule in rules.RULES.items():
        for prerequisite in rule.requires:
            assert prerequisite in rules.proof_tasks()
            assert prerequisite in rules.dependencies(name)
    assert "lint-cdc" in rules.dependencies("synthesis")
    assert "lint-cdc" not in rules.input_producers("synthesis")
    assert "lint-cdc" not in rules.repair_owners("synthesis")


def test_advisory_edges_are_sequencing_only():
    """Conditional sequencing does not introduce a required engineering check."""
    assert rules.ADVISORY_ORDER == {
        "power-analysis": ("timing-analysis",),
    }
    for consumer, prereqs in rules.ADVISORY_ORDER.items():
        producers = rules.input_producers(consumer)
        for p in prereqs:
            assert p not in producers, (
                f"{consumer}: {p} is an input producer, so the advisory edge is redundant"
            )
    # rtl-design is held back by nothing: simulation-plan is neither producer nor advisory.
    assert "rtl-design" not in rules.ADVISORY_ORDER
    assert "simulation-plan" not in rules.input_producers("rtl-design")


def assert_acyclic(graph):
    WHITE, GREY, BLACK = 0, 1, 2
    color = dict.fromkeys(graph, WHITE)

    def _visit(n):
        color[n] = GREY
        for m in graph.get(n, ()):
            if color[m] == GREY:
                pytest.fail(f"cycle through {n}->{m}")
            if color[m] == WHITE:
                _visit(m)
        color[n] = BLACK

    for n in graph:
        if color[n] == WHITE:
            _visit(n)


def test_simulation_does_not_bind_constraint_annotations():
    # Simulation consumes only the RTL file layout, so binding the annotations would
    # let an annotation-only edit falsely invalidate the simulation proof. lint-cdc and
    # synthesis DO bind them — their agents transcribe them into the constraint scripts.
    ann = "Design/rtl-design/constraint-annotations.json"
    sim_globs = [g for gs in rules.RULES["simulation"].inputs.values() for g in gs]
    assert ann not in sim_globs
    for r in ("lint-cdc", "synthesis"):
        globs = [g for gs in rules.RULES[r].inputs.values() for g in gs]
        assert ann in globs, f"{r} should bind the constraint annotations"


def test_carry_no_carry_fields_and_values():
    import rules

    # authors carry everything, drop this round's review record — and only that: the
    # human rulings sit beside it under the same review directory and must carry.
    assert rules.RULES["specification"].carry == ("**",)
    assert rules.RULES["specification"].no_carry == ("spec-review/findings/*",)
    assert rules.RULES["simulation-plan"].carry == ("**",)
    assert rules.RULES["simulation-plan"].no_carry == ("plan-review/findings.md",)
    assert rules.RULES["rtl-design"].carry == ("**",)
    assert rules.RULES["rtl-design"].no_carry == ("semantic-review/*",)
    assert rules.RULES["simulation"].carry == ("**",)
    assert rules.RULES["simulation"].no_carry == ("check-review.md",)
    for task in ("lint-cdc", "synthesis", "timing-analysis", "power-analysis"):
        assert rules.RULES[task].carry == ("**",)
        assert rules.RULES[task].no_carry == ()
    assert rules.RULES["simulation-triage"].carry == ()


def test_triage_has_upstream_inputs_and_no_proof():
    import rules

    r = rules.RULES["simulation-triage"]
    assert r.proof is None
    assert set(r.inputs) >= {"design", "rtl", "plan"}


def test_power_owns_its_plan_and_reuses_verified_material():
    rule = rules.RULES["power-analysis"]
    assert rule.carry == ("**",)
    assert "plan" not in rule.inputs
    assert rules.input_producers("power-analysis") == {
        "specification",
        "simulation",
        "synthesis",
    }
