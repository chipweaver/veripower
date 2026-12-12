"""Opt-in integration with real Codex and a scripted local Responses endpoint.

VERIPOWER_CODEX_TESTS=1 pytest -q tests/unit/test_codex_runtime.py
No model/API key or EDA license is used. Approval replies apply only to the
fixture kernel. These tests exercise Codex session and permission handling.
"""

import json
import os
import queue
import shutil
import subprocess
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(
    os.environ.get("VERIPOWER_CODEX_TESTS") != "1" or not shutil.which("codex"),
    reason="opt-in native Codex runtime probe",
)


def call(name, args, call_id="probe", namespace=None):
    item = {
        "id": f"fc_{call_id}",
        "type": "function_call",
        "call_id": call_id,
        "name": name,
        "arguments": json.dumps(args),
    }
    if namespace:
        item["namespace"] = namespace
    return item


def message(text="probe complete"):
    return {
        "id": "msg_probe",
        "type": "message",
        "role": "assistant",
        "content": [{"type": "output_text", "text": text, "annotations": []}],
    }


def run_codex(
    tmp_path,
    responder,
    decision="decline",
    *,
    approval_policy="on-request",
    codex_rule=None,
    installed=False,
    release=None,
):
    """Drive one app-server turn; fixtures and hook overrides stay under tmp_path."""
    fixture = tmp_path / "plugin"
    (fixture / "framework/scripts").mkdir(parents=True)
    (fixture / ".codex-plugin").mkdir()
    (fixture / "skills/design-flow").mkdir(parents=True)
    (fixture / ".codex-plugin/instructions.md").write_text(
        (ROOT / ".codex-plugin/instructions.md").read_text()
    )
    (fixture / "framework/scripts/kernel.py").write_text(
        "from pathlib import Path\n"
        f"Path({str(tmp_path / 'executed')!r}).write_text('yes')\n"
        "print('fixture judgment executed')\n"
    )
    config = tmp_path / ".codex"
    (config / "rules").mkdir(parents=True)
    if codex_rule:
        pattern = ["python3", str(fixture / "framework/scripts/kernel.py"), "signoff"]
        (config / "rules/codex.rules").write_text(
            f"prefix_rule(pattern={json.dumps(pattern)}, decision={json.dumps(codex_rule)}, "
            'justification="fixture Codex policy")\n'
        )
    shutil.copyfile(
        ROOT / ".codex-plugin/adapter.py", fixture / ".codex-plugin/adapter.py"
    )
    (config / "hooks.json").write_text(
        (ROOT / ".codex-plugin/hooks.json")
        .read_text()
        .replace("${PLUGIN_ROOT}", str(fixture))
    )
    requests = []
    errors = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(body)
            try:
                item = responder(body, len(requests), fixture)
            except Exception as exc:
                errors.append(exc)
                item = message("fixture responder failed")
            events = [
                {"type": "response.created", "response": {"id": "response_probe"}},
                {"type": "response.output_item.added", "output_index": 0, "item": item},
                {"type": "response.output_item.done", "output_index": 0, "item": item},
                {
                    "type": "response.completed",
                    "response": {
                        "id": "response_probe",
                        "status": "completed",
                        "output": [item],
                        "usage": {
                            "input_tokens": 1,
                            "output_tokens": 1,
                            "total_tokens": 2,
                        },
                    },
                },
            ]
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for event in events:
                self.wfile.write(
                    (
                        "event: "
                        + event["type"]
                        + "\ndata: "
                        + json.dumps(event)
                        + "\n\n"
                    ).encode()
                )
            self.wfile.flush()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    args = [
        "codex",
        "app-server",
        "-c",
        'model_providers.veripower_probe={name="probe",'
        f'base_url="http://127.0.0.1:{server.server_port}/v1",'
        'wire_api="responses",requires_openai_auth=false}',
        "-c",
        f'projects.{json.dumps(str(tmp_path))}.trust_level="trusted"',
        "-c",
        "features.code_mode=false",
        "-c",
        "features.code_mode_only=false",
        "-c",
        "features.remote_plugin=false",
        "-c",
        f"features.plugins={'true' if installed else 'false'}",
        "-c",
        "features.hooks=true",
        "-c",
        "features.multi_agent_v2=true",
    ]
    events = []
    inbox = queue.Queue()
    codex_home = tmp_path / "codex-home"
    codex_home.mkdir()
    env = os.environ.copy()
    env["CODEX_HOME"] = str(codex_home)
    if installed:
        (config / "hooks.json").unlink()
        marketplace = tmp_path / "marketplace"
        shutil.copytree(release, marketplace)
        # Exercise Codex's native catalog on its own.
        (marketplace / ".claude-plugin/marketplace.json").unlink()
        subprocess.run(
            ["codex", "plugin", "marketplace", "add", str(marketplace), "--json"],
            env=env,
            check=True,
            capture_output=True,
        )
        result = subprocess.run(
            ["codex", "plugin", "add", "veripower@chipweaver", "--json"],
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )
        fixture = Path(json.loads(result.stdout)["installedPath"])
    with (tmp_path / "stderr.log").open("w") as log:
        process = subprocess.Popen(
            args,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=log,
            text=True,
            env=env,
        )

        def _receive():
            for line in process.stdout:
                inbox.put(json.loads(line))

        threading.Thread(target=_receive, daemon=True).start()

        def _send(payload):
            process.stdin.write(json.dumps(payload) + "\n")
            process.stdin.flush()

        _send(
            {
                "id": 1,
                "method": "initialize",
                "params": {
                    "clientInfo": {"name": "veripower_test", "version": "1"},
                    "capabilities": {"experimentalApi": True},
                },
            }
        )
        deadline = time.monotonic() + 40
        completed = False
        try:
            while time.monotonic() < deadline:
                try:
                    event = inbox.get(timeout=1)
                except queue.Empty:
                    continue
                events.append(event)
                if event.get("id") == 1 and "result" in event:
                    _send({"method": "initialized", "params": {}})
                    if installed:
                        _send(
                            {
                                "id": 9,
                                "method": "hooks/list",
                                "params": {"cwds": [str(tmp_path)]},
                            }
                        )
                    _send(
                        {
                            "id": 2,
                            "method": "thread/start",
                            "params": {
                                "cwd": str(tmp_path),
                                "model": "gpt-5.4",
                                "modelProvider": "veripower_probe",
                                "approvalPolicy": approval_policy,
                                "approvalsReviewer": "user",
                                "sandbox": "workspace-write",
                                "ephemeral": True,
                                # Trust only this test invocation's self-authored fixtures;
                                # never persist trust or bypass command approvals.
                                "config": {"bypass_hook_trust": True},
                            },
                        }
                    )
                elif event.get("id") == 2 and "result" in event:
                    thread_id = event["result"]["thread"]["id"]
                    _send(
                        {
                            "id": 3,
                            "method": "turn/start",
                            "params": {
                                "threadId": thread_id,
                                "input": [
                                    {
                                        "type": "text",
                                        "text": "Run the fixture test; spawn a fixture child if requested by the scripted test.",
                                    }
                                ],
                            },
                        }
                    )
                elif "id" in event and "method" in event:
                    assert event["method"] == "item/commandExecution/requestApproval", (
                        event
                    )
                    _send({"id": event["id"], "result": {"decision": decision}})
                elif (
                    event.get("method") == "turn/completed"
                    and event["params"]["threadId"] == thread_id
                ):
                    completed = True
                    break
                elif "error" in event:
                    pytest.fail(str(event))
        finally:
            (tmp_path / "requests.json").write_text(json.dumps(requests, indent=2))
            (tmp_path / "events.json").write_text(json.dumps(events, indent=2))
            process.terminate()
            process.wait(timeout=5)
            server.shutdown()
            server.server_close()
    assert completed, (tmp_path / "stderr.log").read_text()
    assert not errors, errors
    if installed:
        listed = next(event["result"] for event in events if event.get("id") == 9)
        hooks = [
            hook
            for entry in listed["data"]
            for hook in entry["hooks"]
            if hook.get("pluginId") == "veripower@chipweaver"
        ]
        declared = json.loads((fixture / ".codex-plugin/hooks.json").read_text())[
            "hooks"
        ]
        expected = Counter(
            event[0].lower() + event[1:]
            for event, groups in declared.items()
            for group in groups
            for _ in group["hooks"]
        )
        assert Counter(hook["eventName"] for hook in hooks) == expected, listed
        assert all(Path(hook["sourcePath"]).is_relative_to(fixture) for hook in hooks)
        assert all(hook["trustStatus"] == "untrusted" for hook in hooks)
        assert str(fixture) in json.dumps(requests[0])
    return events, requests


@pytest.mark.parametrize("decision", ["accept", "decline"])
def test_codex_prompt_policy_is_respected(tmp_path, decision):
    def _response(body, number, fixture):
        if number == 1:
            return call(
                "exec_command",
                {
                    "cmd": f"python3 {fixture}/framework/scripts/kernel.py signoff",
                    "workdir": str(tmp_path),
                },
            )
        return message()

    events, unused = run_codex(tmp_path, _response, decision, codex_rule="prompt")
    approvals = [
        e for e in events if e.get("method") == "item/commandExecution/requestApproval"
    ]
    assert len(approvals) == 1
    assert "fixture Codex policy" in approvals[0]["params"]["reason"]
    assert (tmp_path / "executed").exists() == (decision == "accept")


@pytest.mark.parametrize(
    "verb,codex_rule,executed",
    [
        ("signoff", None, True),
        ("signoff --help", None, True),
        ("signoff --workspace M --help", None, True),
        ("signoff", "forbidden", False),
        ("signoff", "prompt", False),
    ],
)
def test_codex_never_policy_respects_rules_without_prompting(
    tmp_path, verb, codex_rule, executed
):
    def _response(body, number, fixture):
        if number == 1:
            return call(
                "exec_command",
                {
                    "cmd": f"python3 {fixture}/framework/scripts/kernel.py {verb}",
                    "workdir": str(tmp_path),
                },
            )
        return message()

    events, unused = run_codex(
        tmp_path, _response, approval_policy="never", codex_rule=codex_rule
    )
    assert not [
        e for e in events if e.get("method") == "item/commandExecution/requestApproval"
    ]
    assert (tmp_path / "executed").exists() == executed


@pytest.mark.parametrize("installed", [False, True])
def test_fresh_native_child_receives_adapter_and_parent_waits(
    tmp_path, installed, release_distribution
):
    child_requests = []

    def _response(body, number, fixture):
        inputs = body.get("input", [])
        is_child = any(
            item.get("type") == "agent_message"
            and "VERIPOWER_CHILD_PROBE" in json.dumps(item.get("content"))
            for item in inputs
        )
        if is_child:
            if installed:
                assert str(fixture) in json.dumps(body)
            child_requests.append(body)
            if not any(
                item.get("call_id") == "child_read"
                and item.get("type") == "function_call_output"
                for item in inputs
            ):
                return call(
                    "exec_command",
                    {
                        "cmd": f"cat {fixture if installed else ROOT}/skills/lint-cdc/SKILL.md",
                        "workdir": str(tmp_path),
                    },
                    "child_read",
                )
            return message("child read the task skill")
        outputs = {
            item.get("call_id"): item.get("output")
            for item in inputs
            if item.get("type") == "function_call_output"
        }
        if "spawn_probe" not in outputs:
            return call(
                "spawn_agent",
                {
                    "message": "VERIPOWER_CHILD_PROBE: read the supplied lint-cdc skill, then finish.",
                    "task_name": "fixture_child",
                    "fork_turns": "none",
                },
                "spawn_probe",
                "collaboration",
            )
        if "wait_probe" not in outputs:
            return call(
                "wait_agent",
                {"timeout_ms": 10000},
                "wait_probe",
                "collaboration",
            )
        return message("parent resumed after child")

    unused, requests = run_codex(
        tmp_path,
        _response,
        installed=installed,
        release=release_distribution[0] / "git",
    )
    assert child_requests, "Codex did not start a child"
    assert "VeriPower on Codex" in json.dumps(child_requests[0])
    assert "Run the fixture test; spawn a fixture child" not in json.dumps(
        child_requests[0]
    )
    assert any(
        "child read the task skill" in json.dumps(request)
        for request in requests
        if request not in child_requests
    )
    parent_after_spawn = next(
        request
        for request in requests
        if request not in child_requests
        and any(
            item.get("call_id") == "spawn_probe"
            and item.get("type") == "function_call_output"
            for item in request.get("input", [])
        )
    )
    assert "VeriPower: if you just launched a task executor" in json.dumps(
        parent_after_spawn
    )
    assert "VeriPower: if you just launched a task executor" not in json.dumps(
        child_requests
    )


def test_failed_spawn_and_ordinary_tools_do_not_remind(tmp_path):
    def _response(body, number, fixture):
        if number == 1:
            return call(
                "exec_command",
                {"cmd": "echo ordinary command", "workdir": str(tmp_path)},
            )
        if number == 2:
            return call(
                "spawn_agent",
                {
                    "message": "This invalid role must not start a child.",
                    "task_name": "invalid_child",
                    "agent_type": "veripower_nonexistent_fixture_role",
                    "fork_turns": "none",
                },
                "failed_spawn",
                "collaboration",
            )
        return message()

    _, requests = run_codex(tmp_path, _response)
    assert len(requests) == 3
    assert "ordinary command" in json.dumps(requests[-1])
    output = next(
        item["output"]
        for item in requests[-1]["input"]
        if item.get("call_id") == "failed_spawn"
        and item.get("type") == "function_call_output"
    )
    assert "unknown agent_type" in str(output), output
    assert "VeriPower: if you just launched a task executor" not in json.dumps(requests)
