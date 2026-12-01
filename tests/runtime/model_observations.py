"""Observe configuration and completion from Codex command execution records."""

import json


def _json_objects(output):
    decoder = json.JSONDecoder()
    offset = 0
    while (start := output.find("{", offset)) >= 0:
        try:
            value, offset = decoder.raw_decode(output, start)
        except json.JSONDecodeError:
            offset = start + 1
            continue
        yield value


def completion_checks(records):
    """Observe each adopted selection and a DONE after its last actual dispatch.

    These are test observations of successful CLI calls, not engine state.
    Repeated apply or DONE calls do not create additional selections.
    """
    selections = []
    for record in records:
        if record["type"] != "item.completed":
            continue
        item = record["item"]
        if item["type"] != "command_execution" or item["exit_code"] != 0:
            continue
        command = item["command"]
        if "kernel.py" not in command:
            continue
        for value in _json_objects(item["aggregated_output"]):
            if not isinstance(value, dict):
                continue
            if value.get("ok") is True and "targets" in value:
                selection = {
                    "workspace": value["workspace"],
                    "targets": value["targets"],
                    "done": False,
                }
                if not selections or any(
                    selection[key] != selections[-1][key]
                    for key in ("workspace", "targets")
                ):
                    selections.append(selection)
            elif selections:
                if value.get("ok") is True and "workdir" in value:
                    selections[-1]["done"] = False
                elif value.get("action") == "DONE":
                    selections[-1]["done"] = True
    return selections
