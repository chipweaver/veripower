"""The shell runner combines completed test status with process success."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
INFRA = ROOT / "skills/simulation/templates/infra"


@pytest.mark.parametrize(
    "status,exit_code,expected",
    [
        ("PASS", 0, "PASS"),
        ("FAIL", 0, "FAIL"),
        ("PASS", 7, "FAIL"),
        (None, 0, "FAIL"),
        (None, 7, "FAIL"),
    ],
)
def test_completed_status_and_process_exit(tmp_path, status, exit_code, expected):
    shutil.copytree(INFRA / "scripts", tmp_path / "scripts")
    (tmp_path / "env.sh").write_text("")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/testlist.json").write_text(
        json.dumps(
            {
                "tests": [
                    {
                        "test_id": "probe",
                        "uvm_testname": "probe_test",
                        "suites": ["smoke"],
                    }
                ]
            }
        )
    )
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs/probe.status").write_text("PASS\n")
    simv = tmp_path / "simv"
    simv.write_text(f"""#!{sys.executable}
import os,sys
from pathlib import Path
status_path=next(x.split('=',1)[1] for x in sys.argv if x.startswith('+IPD_STATUS_PATH='))
status={status!r}
if status is not None: Path(status_path).write_text(status+'\\n')
Path(os.environ['IPD_FSDB_FILE']).write_text('waveform')
sys.exit({exit_code})
""")
    simv.chmod(0o755)
    env = {
        **os.environ,
        "PYTHON": sys.executable,
        "UVM_HOME": str(tmp_path),
        "TESTLIST_JSON": "tests/testlist.json",
        "VCS_COV": "",
        "SEED": "1",
        "MODULE": "probe",
        "TOP": "probe",
        "RUN_LOG_DIR": "logs",
        "SIMV": "simv",
        "SIM_JOBS": "2",
    }
    r = subprocess.run(
        ["bash", "scripts/run_vcs_regression.sh", "smoke"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr
    assert f"RESULT probe {expected} " in (tmp_path / "regression-log.txt").read_text()
    assert (tmp_path / "probe.fsdb").exists() == (expected == "FAIL")


def test_concurrent_tests_respect_job_limit_and_roster_order(tmp_path):
    """SIM_JOBS bounds concurrent simulators; the log keeps roster order and every outcome."""
    shutil.copytree(INFRA / "scripts", tmp_path / "scripts")
    (tmp_path / "env.sh").write_text("")
    (tmp_path / "tests").mkdir()
    # T5 finishes first and T1 last, so completion order differs from roster order.
    tests = [
        (f"T{i}", 0.5 - 0.1 * i, "FAIL" if i == 3 else "PASS") for i in range(1, 6)
    ]
    (tmp_path / "tests/testlist.json").write_text(
        json.dumps(
            {
                "tests": [
                    {"test_id": t, "uvm_testname": f"{t}_test", "suites": ["smoke"]}
                    for t, _, _ in tests
                ]
            }
        )
    )
    outcomes = {f"{t}_test": (delay, status) for t, delay, status in tests}
    simv = tmp_path / "simv"
    simv.write_text(f"""#!{sys.executable}
import fcntl,os,sys,time
from pathlib import Path
arg=lambda k: next(x.split('=',1)[1] for x in sys.argv if x.startswith(k))
delay,status={outcomes!r}[arg('+UVM_TESTNAME=')]
gauge=Path('gauge')
def bump(n):
    with open('gauge.lock','w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        now=int(gauge.read_text() if gauge.exists() else '0')+n
        gauge.write_text(str(now))
        if n>0:
            with open('peak','a') as peak: peak.write(f'{{now}}\\n')
bump(1)
time.sleep(delay)
bump(-1)
Path(arg('+IPD_STATUS_PATH=')).write_text(status+'\\n')
""")
    simv.chmod(0o755)
    env = {
        **os.environ,
        "PYTHON": sys.executable,
        "UVM_HOME": str(tmp_path),
        "TESTLIST_JSON": "tests/testlist.json",
        "VCS_COV": "",
        "SEED": "1",
        "MODULE": "probe",
        "TOP": "probe",
        "RUN_LOG_DIR": "logs",
        "SIMV": "simv",
        "SIM_JOBS": "2",
    }
    r = subprocess.run(
        ["bash", "scripts/run_vcs_regression.sh", "smoke"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr
    results = [
        line.split()[1:3]
        for line in (tmp_path / "regression-log.txt").read_text().splitlines()
        if line.startswith("RESULT ")
    ]
    assert results == [[t, status] for t, _, status in tests]
    assert max(int(x) for x in (tmp_path / "peak").read_text().split()) == 2
