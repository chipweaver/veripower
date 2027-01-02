"""Kernel CLI: validate commands, derive outcomes and coordinate storage updates."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parent))
import configuration  # noqa: E402
import facts  # noqa: E402
import rules  # noqa: E402
import schedule  # noqa: E402
import store  # noqa: E402
import workflow  # noqa: E402


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def cmd_apply(config):
    try:
        root, targets = configuration.load(Path(config))
    except (OSError, ValueError, yaml.YAMLError) as error:
        return {"ok": False, "error": str(error)}
    root.mkdir(parents=True, exist_ok=True)
    workspace = str(root)
    store.freeze_inputs(workspace)
    events = store.read_events(workspace)
    selected = workflow.selection(events)
    if selected is not None and targets == selected[1]["targets"]:
        return {"ok": True, "workspace": workspace, "targets": targets}
    if facts.in_flight(events):
        return {
            "ok": False,
            "error": "collect task runs before selecting targets",
        }
    store.append_event(
        workspace, {"type": "workflow", "targets": targets}, utc_timestamp()
    )
    return {"ok": True, "workspace": workspace, "targets": targets}


def cmd_decide(workspace, *, wake=None, closing=False):
    events = store.read_events(workspace)
    action = schedule.decide(workspace, events, wake=wake, closing=closing)
    if action["action"] == "DISPATCH":
        arguments = ["dispatch", "--workspace", workspace, "--rule", action["rule"]]
        for failed_rule, failed_run in action.get("caused_by", []):
            arguments += ["--caused-by", f"{failed_rule}:{failed_run}"]
        if action.get("diagnosis_refs"):
            arguments += ["--diagnosis-refs", ",".join(action["diagnosis_refs"])]
        if action.get("params"):
            arguments += ["--params", json.dumps(action["params"], sort_keys=True)]
        action["dispatch_args"] = arguments
    return action


def resolve_inputs(workspace: str, rule_name: str) -> dict:
    """Version table of every input selector match (workspace-relative path -> fingerprint).
    Sole source of proof.inputs for proof-producing rules."""
    rule = rules.RULES[rule_name]
    root = Path(workspace)
    table = {}
    for globs in rule.inputs.values():
        for selector in globs:
            for input_path in sorted(root.glob(selector)):
                relative_path = str(input_path.relative_to(root))
                table[relative_path] = facts.fingerprint(input_path)
    return table


def diagnosis_sources(events, diagnosis) -> list[str]:
    """Return the failed run's result and, for triage, the analysis that authored the diagnosis."""
    subject = diagnosis["subject"]
    out = []
    analyst = rules.RULES[subject["proof"]].triage
    if diagnosis["source"] == "triage" and analyst:
        here = next(
            (
                index
                for index, event in enumerate(events)
                if event["type"] == "diagnosis" and event["id"] == diagnosis["id"]
            ),
            len(events),
        )
        run = next(
            (
                event["run"]
                for event in reversed(events[:here])
                if event["type"] == "outcome" and event["rule"] == analyst
            ),
            None,
        )
        if run is not None:
            out.append(
                str(
                    Path(
                        *rules.RULES[analyst].workdir_root,
                        "runs",
                        str(run),
                        "result.json",
                    )
                )
            )
    out.append(
        str(
            Path(
                *rules.RULES[subject["proof"]].workdir_root,
                "runs",
                str(subject["outcome_run"]),
                "result.json",
            )
        )
    )
    return out


def cmd_dispatch(
    workspace,
    rule,
    diagnosis_refs,
    extra_params=None,
    caused_by=None,
):
    """Check input availability and in-flight work, then create and record a run.

    Resolve diagnosis references and causal results before creating the workdir.
    Parameters identify diagnostic inputs; caused_by and diagnosis_refs identify
    the failures and attributions this run addresses."""
    if extra_params is not None and not isinstance(extra_params, dict):
        return {"ok": False, "error": "--params must be a JSON object"}
    events = store.read_events(workspace)
    if any(f["rule"] == rule for f in facts.in_flight(events)):
        return {"ok": False, "error": f"{rule} already in-flight"}
    if not facts.rule_available(workspace, events, rule):
        return {"ok": False, "error": f"{rule} inputs not available"}
    # Check diagnostic parameters before creating a workdir.
    missing = [
        p for p in rules.RULES[rule].params if not (extra_params and p in extra_params)
    ]
    if missing:
        return {
            "ok": False,
            "error": f"{rule} dispatch missing required --params {missing} "
            f"(Rule.params={list(rules.RULES[rule].params)})",
        }
    root = Path(workspace)
    # Resolve the two rework channels BEFORE allocating a run: an unresolvable one is a
    # caller error, and failing here leaves no half-created workdir behind.
    caused_by_paths = []
    for cb_rule, cb_run in caused_by or []:
        rel = Path(
            *rules.RULES[cb_rule].workdir_root, "runs", str(cb_run), "result.json"
        )
        if not (root / rel).is_file():
            return {
                "ok": False,
                "error": f"--caused-by {cb_rule}:{cb_run} has no result.json",
            }
        caused_by_paths.append(str(rel))
    # Resolve the records and decision reasoning named by each diagnosis.
    by_id = {e["id"]: e for e in events if e["type"] == "diagnosis"}
    scope = facts.stale_inputs(workspace, events, rule)
    reasons = []
    for ref in diagnosis_refs or []:
        diag = by_id.get(ref)
        if diag is None:
            return {"ok": False, "error": f"unknown diagnosis ref {ref!r}"}
        for rel in diagnosis_sources(events, diag):
            if rel not in caused_by_paths and (root / rel).is_file():
                caused_by_paths.append(rel)
        if diag.get("reason"):
            reasons.append(diag["reason"])
    run = (
        sum(
            1
            for event in events
            if event["type"] == "dispatch" and event["rule"] == rule
        )
        + 1
    )
    workdir = str(Path(*rules.RULES[rule].workdir_root, "runs", str(run)))
    (root / workdir).mkdir(parents=True, exist_ok=True)
    abs_workdir = root / workdir
    store.carry_self(root, rule, abs_workdir)
    store.write_dispatch(
        root,
        rule,
        abs_workdir,
        extra_params,
        scope,
        caused_by_paths,
        reasons,
    )
    ev = {
        "type": "dispatch",
        "rule": rule,
        "run": run,
        "workdir": workdir,
        "params": dict(extra_params) if extra_params else {},
    }
    if caused_by:
        ev["caused_by"] = [[r, n] for r, n in caused_by]
    if rules.RULES[
        rule
    ].proof:  # only proof-producing rules record the input version table
        ev["inputs"] = resolve_inputs(workspace, rule)
    if diagnosis_refs:
        ev["diagnosis_refs"] = diagnosis_refs
    store.append_event(workspace, ev, utc_timestamp())
    return {
        "ok": True,
        "rule": rule,
        "run": run,
        # CLI paths are absolute; stored event paths remain workspace-relative.
        "workdir": str(abs_workdir.resolve()),
        "skill": rules.RULES[rule].skill,
        "execution": rules.RULES[rule].execution,
    }


def cmd_reap(workspace, rule, run):
    events = store.read_events(workspace)
    # Repeated reaps support interrupted publication.
    dispatch = facts.dispatch_for(events, rule, run)
    if dispatch is None:
        return {"ok": False, "error": f"no dispatch event for {rule} run {run}"}
    task = rules.RULES[rule]
    # A diagnosis can refer to an older failure. A design delivery cannot
    # replace a later run; retries of the current run remain legal.
    superseded = any(
        e["type"] == "dispatch" and e["rule"] == rule and e["run"] > run for e in events
    )
    if superseded and task.proof:
        return {"ok": False, "error": f"{rule} run {run} has been superseded"}
    root = Path(workspace)
    workdir = Path(dispatch["workdir"])
    result, reason = read_result(root / workdir / "result.json", dispatch)
    proofs, diagnoses, outputs = [], [], {}
    if result is None:
        verdict = "blocked"
    else:
        delivery = Path(*task.workdir_root)
        artifacts = result["artifacts"]
        if not superseded:
            try:
                store.promote(root / delivery, root / workdir, artifacts)
            except (OSError, ValueError) as exc:
                return {"ok": False, "error": f"promote failed: {exc}"}
        # Proofs identify public products. A diagnosis names its own run.
        outputs = fingerprint_outputs(
            root, delivery if task.proof else workdir, artifacts
        )
        verdict = result["status"]
        if task.proof:
            proofs.append(
                {"name": task.proof, "verdict": verdict, "inputs": dispatch["inputs"]}
            )
        elif rule == "simulation-triage":
            diagnoses = derive_triage(result, dispatch, outputs, events)
            verdict = "pass"
    outcome_event = {
        "type": "outcome",
        "rule": rule,
        "run": run,
        "verdict": verdict,
        "outputs": outputs,
        "proofs": proofs,
        "tool_versions": tool_versions(),
    }
    if reason:
        outcome_event["reason"] = reason
    if result is not None and result["task_specific"].get("requirements"):
        outcome_event["requirements"] = result["task_specific"]["requirements"]
    store.append_event(workspace, outcome_event, utc_timestamp())
    for diagnosis in diagnoses:  # triage complete -> land the attributions
        store.append_event(workspace, diagnosis, utc_timestamp())
    # The last executor to finish need not own the builds awaiting retirement.
    events.append(outcome_event)
    pending, collected = facts.run_activity(events)
    if not pending:
        store.retire_builds(root, events, collected)
    return {
        "ok": True,
        "rule": rule,
        "run": run,
        "verdict": verdict,
        **({"reason": reason} if reason else {}),
    }


def fingerprint_outputs(root, base, artifacts):
    paths = [base / "result.json", *(base / a["path"] for a in artifacts)]
    return {str(path): facts.fingerprint(root / path) for path in paths}


def tool_versions():
    """Audit-only identity record (never enters validity/re-run decisions):
    tool/library env identities + the plugin's own version."""
    import os
    import subprocess

    identity = {
        k: os.environ[k] for k in ("LIB_DB", "LIB_V", "UVM_HOME") if k in os.environ
    }
    try:
        git_result = subprocess.run(
            [
                "git",
                "-C",
                str(Path(__file__).resolve().parents[2]),
                "describe",
                "--always",
                "--dirty",
            ],
            capture_output=True,
            text=True,
            timeout=5,
        )
        # Record plugin identity when git can resolve the installation.
        if git_result.returncode == 0 and git_result.stdout.strip():
            identity["plugin"] = git_result.stdout.strip()
    except OSError:
        pass  # best-effort: absence never blocks a reap
    return identity


def stale_result_reason(produced_at: str, dispatch_ts: str) -> str | None:
    """Reject results authored before their run's dispatch.

    Compare at second precision to match task timestamps. Results must identify
    their timezone; dispatch timestamps are written by the kernel."""

    try:
        produced = datetime.fromisoformat(produced_at.replace("Z", "+00:00"))
    except ValueError:
        return "produced_at_unparseable"
    if produced.tzinfo is None:
        return "produced_at_unparseable"
    dispatched = datetime.fromisoformat(dispatch_ts.replace("Z", "+00:00"))
    if produced < dispatched.replace(microsecond=0):
        return "stale_result"
    return None


def read_result(result_path: Path, dispatch):
    """One validated result drives publication, recorded versions and judgment."""
    if not result_path.is_file():
        return None, "missing"
    try:
        env = json.loads(result_path.read_text())
    except (ValueError, OSError):
        return None, "unparseable"
    error = store.validate_result(dispatch["rule"], env) or stale_result_reason(
        env["produced_at"], dispatch["ts"]
    )
    return (None, error) if error else (env, None)


def derive_triage(env, dispatch, outputs, events):
    """One diagnosis per cause, skipping those already recorded for this evidence."""
    import uuid

    recorded = []
    for i, event in enumerate(events):
        if (
            event["type"] == "outcome"
            and event["rule"] == dispatch["rule"]
            and event["run"] == dispatch["run"]
            and event["outputs"] == outputs
        ):
            recorded = [
                {k: v for k, v in row.items() if k not in ("id", "ts")}
                for row in events[i + 1 :]
                if row["type"] == "diagnosis"
            ]
            break

    task_specific = env["task_specific"]
    findings = task_specific["findings"]
    sim_hit = dispatch["params"]["sim_run"]
    # Group findings by root cause; their locations and reasoning remain in the analysis.
    causes = list(dict.fromkeys(f["root_cause"] for f in findings)) or [None]
    out = []
    for cause in causes:
        diagnosis = {
            "type": "diagnosis",
            "subject": {"proof": "simulation", "outcome_run": sim_hit},
            "source": "triage",
        }
        if cause is None:
            diagnosis["reason"] = task_specific["reason"]
        else:
            diagnosis["attribution"] = cause
            if cause in rules.repair_owners("simulation"):
                diagnosis["fix_owner"] = cause
        if diagnosis not in recorded:
            diagnosis["id"] = f"diag-{uuid.uuid4().hex[:12]}"
            out.append(diagnosis)
    return out


def cmd_diagnose(
    workspace,
    diag_id,
    subject_proof,
    subject_run,
    attribution,
    fix_owner,
    provenance,
    reason,
    supersedes,
):
    """Record a diagnosis decision with a legal repair owner, provenance and reason."""
    if fix_owner and fix_owner not in rules.repair_owners(subject_proof):
        return {
            "ok": False,
            "error": f"fix_owner {fix_owner!r} is neither {subject_proof!r} nor an input producer",
        }
    if not provenance:
        return {
            "ok": False,
            "error": "diagnose requires --provenance (source=decision)",
        }
    if not reason or not reason.strip():
        return {"ok": False, "error": "diagnose requires --reason (source=decision)"}
    ev = {
        "type": "diagnosis",
        "id": diag_id,
        "subject": {"proof": subject_proof, "outcome_run": subject_run},
        "source": "decision",
        "provenance": provenance,
        "reason": reason,
    }
    if attribution is not None:
        ev["attribution"] = attribution
    if fix_owner:
        ev["fix_owner"] = fix_owner
    if supersedes:
        ev["supersedes"] = supersedes
    store.append_event(workspace, ev, utc_timestamp())
    return {"ok": True, "id": diag_id}


def cmd_signoff(workspace, provenance, reason):
    """Check signoff readiness and record the authorized acceptance with its basis."""
    events = store.read_events(workspace)
    reason_blocked = facts.signoff_gate(workspace, events)
    if reason_blocked is not None:
        return {"ok": False, "error": reason_blocked}
    # Capture the evidence being accepted before appending the decision.
    basis = facts.signoff_basis(events)
    ev = {"type": "signoff", "provenance": provenance, "reason": reason}
    store.append_event(workspace, ev, utc_timestamp())
    return {
        "ok": True,
        "workspace": workspace,
        "provenance": provenance,
        "basis": basis,
    }


def cmd_status(workspace):
    events = store.read_events(workspace)
    selected = workflow.selection(events)
    return {
        "workspace": workspace,
        "targets": selected[1]["targets"] if selected is not None else None,
        "required": sorted(facts.required_tasks(workspace, events)),
        "tasks": facts.projection(workspace, events),
        "signed_off": facts.signed_off(workspace, events),
    }


def cmd_consequences(workspace, paths):
    """For each queried path, the currently-VALID proofs that would flip to invalid if
    that path's content changed — recomputed from the recorded input/output version
    tables of each proof's latest outcome (the same tables facts.proof_valid compares
    against disk), without touching disk."""
    events = store.read_events(workspace)
    out: dict[str, list[str]] = {}
    for path in paths:
        affected = []
        for rule_name, r in rules.RULES.items():
            if not r.proof:
                continue
            hit = facts.proof_outcome(events, r.proof)
            if hit is None:
                continue
            unused, outcome = hit
            proof = next(p for p in outcome["proofs"] if p["name"] == r.proof)
            touched = set(proof.get("inputs", {})) | set(outcome.get("outputs", {}))
            # A tree fingerprint covers every path below it.
            covered = any(path == t or path.startswith(t + "/") for t in touched)
            if covered and facts.proof_valid(workspace, events, r.proof):
                affected.append(r.proof)
        out[path] = affected
    return {"paths": out}


def main():
    parser = argparse.ArgumentParser(prog="kernel.py")
    subcommands = parser.add_subparsers(dest="verb", required=True)
    workspace_help = (
        "path to the workspace directory — the one holding intent/, events.jsonl, "
        "Design/ and Verification/. Relative paths resolve against the current directory, "
        "so an absolute path works from anywhere (e.g. --workspace ~/chips/mydesign, or "
        "--workspace . inside it)."
    )
    apply_parser = subcommands.add_parser("apply")
    apply_parser.add_argument(
        "--config",
        required=True,
        type=Path,
        help="declaration containing workspace and targets; targets fixed until completion",
    )
    decide_parser = subcommands.add_parser("decide")
    decide_parser.add_argument("--workspace", required=True, help=workspace_help)
    decide_parser.add_argument(
        "--wake",
        default=None,
        metavar="RULE:RUN",
        help="reap a run whose executor has exited, including one that left no result.json",
    )
    decide_parser.add_argument(
        "--closing",
        action="store_true",
        help="check signoff readiness at completion and return its basis; "
        "unmet signoff requirements return ESCALATE",
    )
    dispatch_parser = subcommands.add_parser("dispatch")
    dispatch_parser.add_argument("--workspace", required=True, help=workspace_help)
    dispatch_parser.add_argument("--rule", required=True, choices=list(rules.RULES))
    dispatch_parser.add_argument(
        "--caused-by",
        action="append",
        default=None,
        metavar="RULE:RUN",
        help="a failure this dispatch answers, e.g. --caused-by synthesis:1; repeat once "
        "per failure so a multi-cause rework names them all",
    )
    dispatch_parser.add_argument(
        "--diagnosis-refs",
        default=None,
        help="comma-separated diagnosis ids this auto-rebuild rests on (audit)",
    )
    dispatch_parser.add_argument(
        "--params",
        default=None,
        help="JSON object merged into the dispatch event's params, e.g. "
        "--params '{\"sim_run\": 5}' (simulation-triage; rules.RULES[rule].params "
        "names what a rule expects)",
    )
    reap_parser = subcommands.add_parser("reap")
    reap_parser.add_argument("--workspace", required=True, help=workspace_help)
    reap_parser.add_argument("--rule", required=True, choices=list(rules.RULES))
    reap_parser.add_argument("--run", required=True, type=int)
    diagnose_parser = subcommands.add_parser("diagnose")
    diagnose_parser.add_argument("--workspace", required=True, help=workspace_help)
    diagnose_parser.add_argument("--id", required=True, dest="diag_id")
    diagnose_parser.add_argument(
        "--subject-proof", required=True, choices=rules.proof_tasks()
    )
    diagnose_parser.add_argument("--subject-run", required=True, type=int)
    diagnose_parser.add_argument("--attribution", default=None)
    diagnose_parser.add_argument(
        "--fix-owner", default=None, choices=rules.proof_tasks()
    )
    diagnose_parser.add_argument("--provenance", required=True)
    diagnose_parser.add_argument("--reason", required=True)
    diagnose_parser.add_argument("--supersedes", default=None)
    signoff_parser = subcommands.add_parser("signoff")
    signoff_parser.add_argument("--workspace", required=True, help=workspace_help)
    signoff_parser.add_argument("--provenance", required=True)
    signoff_parser.add_argument("--reason", required=True)
    status_parser = subcommands.add_parser("status")
    status_parser.add_argument("--workspace", required=True, help=workspace_help)
    consequences_parser = subcommands.add_parser("consequences")
    consequences_parser.add_argument("--workspace", required=True, help=workspace_help)
    consequences_parser.add_argument("--paths", nargs="+", required=True)
    args = parser.parse_args()
    if args.verb == "apply":
        print(json.dumps(cmd_apply(args.config), indent=2, ensure_ascii=False))
        return
    # Reject nonexistent workspace directories before querying or mutating them.
    root = Path(args.workspace).resolve()
    if not root.is_dir():
        sys.exit(f"kernel.py {args.verb}: no workspace directory at {root.resolve()}")
    args.workspace = str(root)
    refs = (
        args.diagnosis_refs.split(",")
        if getattr(args, "diagnosis_refs", None)
        else None
    )
    caused_by = []
    for spec in getattr(args, "caused_by", None) or []:
        cb_rule, unused, cb_run = spec.partition(":")
        if cb_rule not in rules.RULES or not cb_run.isdigit() or int(cb_run) < 1:
            print(
                json.dumps(
                    {
                        "ok": False,
                        "error": f"--caused-by {spec!r} is not <rule>:<run> with a known "
                        f"rule and a positive run",
                    },
                    indent=2,
                    ensure_ascii=False,
                )
            )
            return
        caused_by.append((cb_rule, int(cb_run)))
    extra_params = None
    if getattr(args, "params", None):
        try:
            extra_params = json.loads(args.params)
        except json.JSONDecodeError as e:
            print(
                json.dumps(
                    {"ok": False, "error": f"--params JSON parse error: {e}"},
                    indent=2,
                    ensure_ascii=False,
                )
            )
            return
    handlers = {
        "decide": lambda: cmd_decide(
            args.workspace,
            wake=args.wake,
            closing=args.closing,
        ),
        "dispatch": lambda: cmd_dispatch(
            args.workspace,
            args.rule,
            refs,
            extra_params,
            caused_by,
        ),
        "reap": lambda: cmd_reap(args.workspace, args.rule, args.run),
        "diagnose": lambda: cmd_diagnose(
            args.workspace,
            args.diag_id,
            args.subject_proof,
            args.subject_run,
            args.attribution,
            args.fix_owner,
            args.provenance,
            args.reason,
            args.supersedes,
        ),
        "signoff": lambda: cmd_signoff(args.workspace, args.provenance, args.reason),
        "status": lambda: cmd_status(args.workspace),
        "consequences": lambda: cmd_consequences(args.workspace, args.paths),
    }
    store.freeze_inputs(args.workspace)
    print(json.dumps(handlers[args.verb](), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
