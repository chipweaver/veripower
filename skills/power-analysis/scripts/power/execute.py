"""Run authored experiments or independently calculate their power."""

import os
import shutil
import subprocess
from pathlib import Path

from power.bootstrap import implementation
from power.scenarios import load


def complete(saif, status):
    return (
        saif.is_file()
        and saif.stat().st_size > 0
        and status.is_file()
        and status.read_text().strip() == "PASS"
    )


def run(workdir, mode):
    workdir = Path(workdir).resolve()
    (workdir / "result.json").unlink(missing_ok=True)
    scenario_ids = load(workdir)
    # Clear the whole selected set before launching anything, including attempts interrupted
    # before reaching later scenarios. No old report may qualify a new partial execution.
    for scenario_id in scenario_ids:
        reports = workdir / "reports_ptpx" / scenario_id
        if reports.exists():
            shutil.rmtree(reports)
        if mode in ("compile", "simulate"):
            for suffix in ("saif", "status"):
                (workdir / "saif" / f"{scenario_id}.{suffix}").unlink(missing_ok=True)
    netlist = implementation(workdir, os.environ.get("POWER_TOP"))
    tool_environment = dict(
        os.environ,
        TOP=netlist.name.removesuffix("_syn.v"),
        NETLIST=str(netlist),
        SDC_FILE=str(netlist.with_suffix(".sdc")),
        SDF_FILE=str(netlist.with_suffix(".sdf")),
    )

    def launch(command, log):
        with log.open("w") as output:
            return subprocess.run(
                command,
                cwd=workdir,
                env=tool_environment,
                stdout=output,
                stderr=subprocess.STDOUT,
            ).returncode

    if mode == "compile":
        exit_code = launch(
            ["bash", "experiment/compile.sh"], workdir / "gls-compile-log.txt"
        )
        if exit_code:
            return exit_code
        return subprocess.run(
            ["bash", "scripts/check_sdf_annotated.sh", "gls-compile-log.txt"],
            cwd=workdir,
        ).returncode

    failed_scenarios = []
    for scenario_id in scenario_ids:
        saif_path = workdir / "saif" / f"{scenario_id}.saif"
        status_path = saif_path.with_suffix(".status")
        reports = workdir / "reports_ptpx" / scenario_id
        if mode == "simulate":
            saif_path.parent.mkdir(exist_ok=True)
            command = [
                "bash",
                "experiment/run.sh",
                scenario_id,
                str(saif_path),
                str(status_path),
            ]
            log = saif_path.with_suffix(".run.log")
        else:
            if not complete(saif_path, status_path):
                print(
                    f"[power calculate] {scenario_id}: missing activity or successful experiment completion",
                    flush=True,
                )
                failed_scenarios.append(scenario_id)
                continue
            pending = workdir / ".pending" / scenario_id
            if pending.exists():
                shutil.rmtree(pending)
            pending.mkdir(parents=True)
            tool_environment.update(
                SCENARIO=scenario_id, SAIF_FILE=str(saif_path), REPORTS_DIR=str(pending)
            )
            command = ["pt_shell", "-f", "scripts/ptpx.tcl"]
            log = pending / "ptpx.log"
        print(f"[power {mode}] {scenario_id}: {log}", flush=True)
        exit_code = launch(command, log)
        if mode == "simulate":
            if exit_code or not complete(saif_path, status_path):
                status_path.write_text("FAIL\n")
                failed_scenarios.append(scenario_id)
        elif (
            exit_code
            or any(
                line.startswith(("Error:", "ERROR:"))
                for line in log.read_text(errors="replace").splitlines()
            )
            or not (pending / "power_flat.rpt").is_file()
        ):
            failed_scenarios.append(scenario_id)
        else:
            reports.parent.mkdir(exist_ok=True)
            pending.replace(
                reports
            )  # Only a completed tool process publishes gradeable reports.
    if failed_scenarios:
        print(f"[power {mode}] failed: {', '.join(failed_scenarios)}", flush=True)
    return int(bool(failed_scenarios))
