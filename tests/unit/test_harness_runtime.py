"""Opt-in native adapter checks with local scripted responses, no model or EDA keys."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from skills_source import skill_names

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(
    os.environ.get("VERIPOWER_OPENCODE_TESTS") != "1",
    reason="opt-in OpenCode 2 runtime probe",
)
@pytest.mark.parametrize("policy", ["allow", "deny"])
def test_opencode_package_background_completion_and_permissions(
    tmp_path, policy, release_distribution
):
    binary = os.environ.get("VERIPOWER_OPENCODE_BIN", "opencode")
    version = subprocess.check_output([binary, "--version"], text=True)
    assert "v2." in version, version
    output, manifest = release_distribution
    package = output / manifest["artifacts"]["npm"]["filename"]
    result = subprocess.run(
        [
            "python3",
            str(ROOT / "tests/runtime/opencode.py"),
            binary,
            str(package),
            str(tmp_path / "workspace"),
            policy,
            json.dumps(skill_names(output / "npm")),
        ],
        text=True,
        capture_output=True,
        timeout=90,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.skipif(
    "VERIPOWER_DSH_NODE_MODULES" not in os.environ,
    reason="opt-in published DeepSeek Harness runtime probe",
)
def test_dsh_native_registration_prompt_and_post_execute_decisions(
    tmp_path, release_distribution
):
    modules = Path(os.environ["VERIPOWER_DSH_NODE_MODULES"])
    fixture = tmp_path / "plugin"
    (fixture / ".dsh/plugins").mkdir(parents=True)
    installed = release_distribution[0] / "npm"
    shutil.copyfile(
        installed / ".dsh/plugins/veripower.js", fixture / ".dsh/plugins/veripower.js"
    )
    shutil.copytree(installed / "skills", fixture / "skills")
    shutil.copytree(installed / "framework", fixture / "framework")
    (fixture / "node_modules").symlink_to(modules, target_is_directory=True)
    shutil.copyfile(installed / "package.json", fixture / "package.json")
    (tmp_path / "node_modules").symlink_to(modules, target_is_directory=True)
    runner = tmp_path / "probe.mjs"
    shutil.copyfile(ROOT / "tests/runtime/dsh.mjs", runner)
    result = subprocess.run(
        [
            "node",
            str(runner),
            (fixture / ".dsh/plugins/veripower.js").as_uri(),
            json.dumps(skill_names(installed)),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.skipif(
    os.environ.get("VERIPOWER_CLAUDE_TESTS") != "1" or not shutil.which("claude"),
    reason="opt-in Claude Code runtime probe",
)
@pytest.mark.parametrize(
    "mode", ["background", "default", "foreground", "failure", "deny", "streaming"]
)
def test_claude_native_execution_context_and_permissions(
    tmp_path, mode, release_distribution
):
    result = subprocess.run(
        [
            "python3",
            str(ROOT / "tests/runtime/claude.py"),
            "claude",
            str(release_distribution[0] / "git"),
            str(tmp_path / "workspace"),
            mode,
        ],
        text=True,
        capture_output=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
