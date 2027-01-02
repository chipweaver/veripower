"""Select the next action from current facts and unresolved repairs."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import facts  # noqa: E402
import rules  # noqa: E402
import workflow  # noqa: E402


def active_diagnoses(events: list[dict], rule: str, outcome: dict) -> list[dict]:
    """Return unsuperseded diagnoses for this failure's run, in event order."""
    superseded_ids = {
        event["supersedes"]
        for event in events
        if event["type"] == "diagnosis" and event.get("supersedes")
    }
    return [
        event
        for event in events
        if event["type"] == "diagnosis"
        and event["id"] not in superseded_ids
        and event["subject"]["proof"] == rule
        and event["subject"]["outcome_run"] == outcome["run"]
    ]


def resolve_repair_owners(
    workspace: str, events: list[dict], rule: str, failure_index: int, outcome: dict
) -> dict:
    """Resolve repair owners from diagnoses, the task's result, then its diagnostic rule.

    An unresolved diagnosis holds the failure for clarification; otherwise group
    diagnoses by owner and record when each attribution became known."""
    diagnoses = active_diagnoses(events, rule, outcome)
    if diagnoses:  # source 1: a later analysis outranks the task's own self-report
        if not all(diagnosis.get("fix_owner") for diagnosis in diagnoses):
            return {
                "attribution": diagnoses[-1].get("attribution"),
                "owners": [],
                "unroutable": diagnoses,
            }
        owners = {}
        for diagnosis in diagnoses:
            owner_state = owners.setdefault(
                diagnosis["fix_owner"],
                {
                    "owner": diagnosis["fix_owner"],
                    "since": failure_index,
                    "diagnoses": [],
                },
            )
            owner_state["since"] = max(
                owner_state["since"],
                next(index for index, event in enumerate(events) if event is diagnosis),
            )
            owner_state["diagnoses"].append(diagnosis)
        return {
            "attribution": diagnoses[-1].get("attribution"),
            "owners": sorted(
                owners.values(), key=lambda owner_state: owner_state["since"]
            ),
            "unroutable": [],
        }
    declared_owner = facts.declared_fix_owner(
        workspace, rule
    )  # source 2: the failing task's own envelope
    if declared_owner:
        return {
            "attribution": declared_owner,
            "owners": (
                [{"owner": declared_owner, "since": failure_index, "diagnoses": []}]
                if declared_owner in rules.repair_owners(rule)
                else []
            ),
            "unroutable": [],
        }
    # source 3: nobody named anyone, so the task's declared diagnostic must find out
    triage = rules.RULES[rule].triage
    return {
        "attribution": None,
        "owners": [{"owner": triage, "since": failure_index, "diagnoses": []}]
        if triage
        else [],
        "unroutable": [],
    }


def repair_started(events: list[dict], since: int, owner: str) -> bool:
    """Check owner dispatches after attribution using each run's latest collection."""
    completions = {
        (event["rule"], event["run"]): event
        for event in events
        if event["type"] == "outcome"
    }
    for index, event in enumerate(events):
        if index <= since or event["type"] != "dispatch" or event["rule"] != owner:
            continue
        completion = completions.get((owner, event["run"]))
        if completion is None or completion["verdict"] != "blocked":
            return True
    return False


def failures(workspace: str, events: list[dict]) -> list[dict]:
    """List unresolved failed assessments; blocked attempts do not replace them."""
    out = []
    for rule in rules.proof_tasks():
        latest_failure = next(
            (
                (index, event)
                for index, event in reversed(list(enumerate(events)))
                if event["type"] == "outcome"
                and event["rule"] == rule
                and event["verdict"] != "blocked"
            ),
            None,
        )
        if latest_failure is None or latest_failure[1]["verdict"] != "fail":
            continue
        outcome_index, outcome = latest_failure
        out.append(
            {
                "rule": rule,
                "run": outcome["run"],
                "idx": outcome_index,
                **resolve_repair_owners(
                    workspace, events, rule, outcome_index, outcome
                ),
            }
        )
    return out


def owed(events: list[dict], fails: list[dict]) -> list[dict]:
    """Return unresolved failure-owner pairs after excluding owners that have acted."""
    out = []
    for failure in fails:
        failure_context = {k: v for k, v in failure.items() if k != "owners"}
        for owner_state in failure["owners"]:
            if not repair_started(events, owner_state["since"], owner_state["owner"]):
                out.append({**failure_context, **owner_state})
    return out


def escalation(failure: dict) -> dict:
    """Describe why the failure cannot be assigned an automatic repair."""
    rule, attribution = failure["rule"], failure["attribution"]
    if failure["unroutable"]:
        return {
            "rule": rule,
            "reason": f"{rule}: diagnosis named no fix_owner",
            "candidates": [
                {
                    "diagnosis": diagnosis["id"],
                    **{
                        key: diagnosis[key]
                        for key in ("attribution", "fix_owner", "reason")
                        if key in diagnosis
                    },
                }
                for diagnosis in failure["unroutable"]
            ],
        }
    if attribution is None:
        return {"rule": rule, "reason": f"{rule}: envelope named no fix_owner"}
    return {
        "rule": rule,
        "reason": f"{rule}: fix_owner {attribution!r} is neither itself nor an input producer",
    }


def dependencies_ready(rule_name: str, pending: set[str], inflight: list[dict]) -> bool:
    """Check producer and consumer dependencies before starting a rule.

    An in-flight producer or consumer blocks the rule. A producer that is only a
    candidate blocks proof-producing work; diagnostics can analyze a past run."""
    closure = workflow.closure({rule_name}) - {rule_name}
    running = {execution["rule"] for execution in inflight}
    if any(task_name in closure for task_name in running):
        return False
    if rules.RULES[rule_name].proof and any(
        producer != rule_name and producer in closure for producer in pending - running
    ):
        return False
    return not any(rule_name in rules.input_closure(task_name) for task_name in running)


def ready_to_reap(workspace, inflight, wake):
    """Select a run with a result, or the exited executor identified by --wake."""
    if wake and ":" in wake:
        task_name, unused, run_number = wake.partition(":")
        if run_number.isdigit() and any(
            run["rule"] == task_name and run["run"] == int(run_number)
            for run in inflight
        ):
            return {"action": "REAP", "rule": task_name, "run": int(run_number)}
    ready = [
        execution
        for execution in inflight
        if (Path(workspace) / execution["workdir"] / "result.json").is_file()
    ]
    if not ready:
        return None
    ready.sort(
        key=lambda execution: (
            rules.FORWARD_PRIORITY.index(execution["rule"])
            if execution["rule"] in rules.FORWARD_PRIORITY
            else 99
        )
    )
    return {"action": "REAP", "rule": ready[0]["rule"], "run": ready[0]["run"]}


def ready_tasks(workspace, events, inflight, repair, work, valid):
    """Build and order runnable work from required conclusions and repair duties."""
    owed_rules = {
        failure["rule"]
        for owner, failures in repair.items()
        for failure in failures
        if failure["rule"] != owner
    }
    running = {execution["rule"] for execution in inflight}
    pool = (work | set(repair)) - owed_rules - running
    # Only an invalid predecessor that is scheduled or running can hold a task.
    coming = (pool | running) - valid
    startable = [
        task_name
        for task_name in pool
        if coming.isdisjoint(rules.ADVISORY_ORDER.get(task_name, ()))
        and facts.rule_available(workspace, events, task_name, valid=valid)
    ]
    pending = running | set(startable)
    available_tasks = [
        task_name
        for task_name in startable
        if dependencies_ready(task_name, pending, inflight)
    ]
    return sorted(
        available_tasks,
        key=lambda task_name: (
            # answer a failure before building anything: a proof still owed against is going
            # to be re-verified either way, and doing it before the fix lands spends it twice
            0 if task_name in repair else 1,
            # Start independent background tasks before main-thread work.
            0 if rules.RULES[task_name].execution == "subagent" else 1,
            rules.FORWARD_PRIORITY.index(task_name)
            if task_name in rules.FORWARD_PRIORITY
            else -1,
        ),
    )


def dispatch_action(rule, repair):
    """The DISPATCH, carrying every failure this round is answerable for."""
    action = {
        "action": "DISPATCH",
        "rule": rule,
        "execution": rules.RULES[rule].execution,
    }
    group = repair.get(rule, [])
    if group:
        action["caused_by"] = [[failure["rule"], failure["run"]] for failure in group]
        diagnosis_ids = [
            diagnosis["id"] for failure in group for diagnosis in failure["diagnoses"]
        ]
        if diagnosis_ids:
            action["diagnosis_refs"] = diagnosis_ids
        # A rule that declares params is being dispatched AT one of these failures — today
        # only the diagnostic, which needs the run it must open.
        if "sim_run" in rules.RULES[rule].params:
            action["params"] = {"sim_run": group[0]["run"]}
    return action


def settle(workspace, events, inflight, work, valid, closing):
    """Return YIELD, DONE or the remaining blocker when no rule can start."""
    if inflight:
        return {
            "action": "YIELD",
            "in_flight": [{"rule": e["rule"], "run": e["run"]} for e in inflight],
        }
    if work:
        return {
            "action": "ESCALATE",
            "reason": f"intent tree incomplete: {rules.INTENT_DOC} is not there, "
            "and no task produces it",
        }
    if closing:
        # No outstanding work: the only remaining gate is undeclared material.
        for proof in rules.proof_tasks():
            if proof in valid and (
                reason := facts.unrecorded_issue(workspace, events, proof)
            ):
                return {"action": "ESCALATE", "reason": reason}
        return {"action": "DONE", "basis": facts.signoff_basis(events)}
    return {"action": "DONE"}


def decide(
    workspace: str,
    events: list[dict],
    *,
    wake: str | None = None,
    closing: bool = False,
) -> dict:
    """Four steps, first one that can act wins."""
    inflight = facts.in_flight(events)

    reap = ready_to_reap(workspace, inflight, wake)
    if reap:
        return reap

    if workflow.selection(events) is None:
        return {
            "action": "ESCALATE",
            "reason": "no task configuration: use apply --config <file>",
        }
    failed_tasks = failures(workspace, events)
    unclear = [failure for failure in failed_tasks if not failure["owners"]]
    if unclear:
        # Clarify unresolved attribution before scheduling repairs.
        return {"action": "ESCALATE", **escalation(unclear[0])}
    # ↓ every failure below this line has an owner
    pending_repairs = owed(events, failed_tasks)

    repair: dict[str, list[dict]] = {}
    for failure in pending_repairs:
        repair.setdefault(failure["owner"], []).append(failure)
    required = facts.required_tasks(workspace, events)
    valid = {name for name in required if facts.proof_valid(workspace, events, name)}
    work = required - valid
    candidates = ready_tasks(workspace, events, inflight, repair, work, valid)
    if candidates:
        return dispatch_action(candidates[0], repair)

    return settle(workspace, events, inflight, work, valid, closing)
