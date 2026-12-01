"""Unified declarations operate persistent engineering trees through the real CLI."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

SCRIPT = Path(__file__).resolve().parents[2] / "framework/scripts/kernel.py"


def command(cwd, *arguments):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *map(str, arguments)],
        cwd=cwd,
        capture_output=True,
        text=True,
    )


def response(cwd, *arguments):
    process = command(cwd, *arguments)
    assert process.returncode == 0, process.stderr
    return json.loads(process.stdout)


def declare(path, workspace, targets=None):
    path.write_text(
        yaml.safe_dump(
            {"workspace": str(workspace), "targets": targets or ["specification"]}
        )
    )


@pytest.mark.parametrize("absolute", [False, True])
def test_create_and_reapply_from_different_working_directories(tmp_path, absolute):
    declarations, caller = tmp_path / "declarations", tmp_path / "caller"
    declarations.mkdir()
    caller.mkdir()
    workspace = declarations / "projects/design project"
    config = declarations / "engineering.yaml"
    declare(config, workspace if absolute else "projects/design project")
    accepted = response(caller, "apply", "--config", config)
    assert accepted == {
        "ok": True,
        "workspace": str(workspace),
        "targets": ["specification"],
    }
    assert list(workspace.iterdir()) == [workspace / "events.jsonl"]
    history = (workspace / "events.jsonl").read_bytes()
    assert response(declarations, "apply", "--config", config.name) == accepted
    assert (workspace / "events.jsonl").read_bytes() == history
    assert not (caller / "projects").exists()
    config.unlink()
    status = response(caller, "status", "--workspace", workspace)
    assert status["workspace"] == str(workspace) and "module" not in status
    assert status["targets"] == ["specification"]
    assert status["stages"]["specification"] == "missing"
    assert response(caller, "decide", "--workspace", workspace)["action"] == "ESCALATE"


def test_existing_materials_are_preserved_and_protected_without_becoming_proofs(
    tmp_path,
):
    workspace = tmp_path / "existing"
    (workspace / "intent").mkdir(parents=True)
    intent = workspace / "intent/brainstorm.md"
    intent.write_text("Original engineering requirements")
    (workspace / "notes.txt").write_text("Existing engineering notes")
    config = tmp_path / "engineering.yaml"
    declare(config, "existing")
    assert response(tmp_path, "apply", "--config", config)["ok"]
    assert intent.read_text() == "Original engineering requirements"
    assert not intent.stat().st_mode & 0o200
    assert (workspace / "notes.txt").read_text() == "Existing engineering notes"
    status = response(tmp_path, "status", "--workspace", workspace)
    assert status["stages"]["specification"] == "missing"
    action = response(tmp_path, "decide", "--workspace", workspace)
    assert action["rule"] == "specification"
    assert action["dispatch_args"][:3] == ["dispatch", "--workspace", str(workspace)]


@pytest.mark.parametrize(
    "document",
    [
        None,
        {},
        {"targets": ["specification"]},
        {"workspace": "new"},
        {"workspace": "", "targets": ["specification"]},
        {"workspace": "  ", "targets": ["specification"]},
        {"workspace": 3, "targets": ["specification"]},
        {"workspace": "new", "targets": []},
        {"workspace": "new", "targets": ["nonexistent"]},
        {"workspace": "new", "targets": ["simulation-triage"]},
        {"workspace": "new", "targets": ["specification"], "other": True},
    ],
)
def test_invalid_declaration_does_not_create_or_change_engineering_tree(
    tmp_path, document
):
    config = tmp_path / "engineering.yaml"
    config.write_text(yaml.safe_dump(document))
    assert not response(tmp_path, "apply", "--config", config)["ok"]
    assert list(tmp_path.iterdir()) == [config]


def test_path_naming_a_file_fails_without_replacing_it(tmp_path):
    occupied = tmp_path / "occupied"
    occupied.write_text("Keep this file")
    config = tmp_path / "engineering.yaml"
    declare(config, "occupied")
    assert command(tmp_path, "apply", "--config", config).returncode != 0
    assert occupied.read_text() == "Keep this file"


def test_switching_workspace_selects_another_tree_while_original_work_is_active(
    tmp_path,
):
    config = tmp_path / "engineering.yaml"
    first, second = tmp_path / "first", tmp_path / "second"
    (first / "intent").mkdir(parents=True)
    (first / "intent/brainstorm.md").write_text("First engineering task")
    declare(config, "first")
    response(tmp_path, "apply", "--config", config)
    run = response(
        tmp_path, "dispatch", "--workspace", first, "--rule", "specification"
    )
    assert run["ok"]
    history = (first / "events.jsonl").read_bytes()
    declare(config, "second", ["synthesis"])
    assert response(tmp_path, "apply", "--config", config)["workspace"] == str(second)
    assert (first / "events.jsonl").read_bytes() == history
    assert not (second / "intent").exists()
    assert response(tmp_path, "decide", "--workspace", first)["action"] == "YIELD"
    assert response(tmp_path, "status", "--workspace", second)["targets"] == [
        "synthesis"
    ]


@pytest.mark.parametrize(
    "arguments",
    [
        ["apply", "--workspace", "existing"],
        ["apply", "--module", "existing"],
        ["status", "--module", "existing"],
        ["decide", "--module", "existing"],
    ],
)
def test_replaced_arguments_are_not_compatibility_aliases(tmp_path, arguments):
    config = tmp_path / "engineering.yaml"
    declare(config, "new")
    if arguments[0] == "apply":
        arguments = [*arguments, "--config", config]
    assert command(tmp_path, *arguments).returncode == 2
    assert not (tmp_path / "new").exists()
