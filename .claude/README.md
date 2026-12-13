# VeriPower on Claude Code

VeriPower uses Claude Code's native plugin discovery, skills and subagents. The
shared design flow lives in `framework/` and `skills/`; Claude Code supplies native execution tools.
This integration was checked with Claude Code 2.1.332.

## Install

```bash
claude plugin install veripower --marketplace chipweaver/veripower#release
```

The install command uses user scope by default. Use `--scope project` or
`--scope local` when that is the intended scope. Select the matching scope when
enabling, disabling or uninstalling the plugin. See Claude Code's
[plugin guide](https://code.claude.com/docs/en/discover-plugins) for scope and loading rules.

To load a working copy for one session:

```bash
claude --plugin-dir /path/to/veripower
```

Start a fresh session with the plugin enabled and ask it to list the VeriPower
skills. With reviewed requirements at `{workspace_dir}/intent/brainstorm.md`, run
`veripower:design-flow` for the workspace's absolute path. If requirements need
discussion, use `veripower:brainstorm` in a separate session first.

Task preparation and continuation are covered in the [User Guide](../docs/USER-MANUAL.md).
Python, EDA tools, licenses and libraries are covered in the
[EDA environment guide](../docs/eda-env.md).

## Runtime behavior

SessionStart and SubagentStart supply the kernel path and native tool mappings.
Skills use the `veripower:` namespace. The shared design-flow skill arranges
execution in the main conversation or a background subagent and collects
the results through the kernel.

When Agent reports a background launch, [the adapter hooks](hooks.json) add a
scheduling reminder to its result. They use the native launch status and preserve
the tool output; Claude Code controls execution permissions.

For programmatic runs with long background work, keep a streaming-input session
open until its executors finish. Closing stdin starts Claude Code's bounded
background wait; see the native [session lifecycle](https://code.claude.com/docs/en/headless#background-tasks-at-exit).

## Update or remove

Collect active task executors before updating or removing the plugin.

Refresh the marketplace catalog, then update the installed plugin:

```bash
claude plugin marketplace update chipweaver
claude plugin update veripower@chipweaver
```

Marketplace refresh updates the catalog. For a Git installation, plugin update
installs a newer plugin version; source changes under the same version leave the
installed copy unchanged.

Claude Code also supports plugin reload operations. A fresh session loads the
updated plugin and runs VeriPower's SessionStart hook with its current installed
paths. For `--plugin-dir`, update the checkout and start a new session with that path.

To remove the user-scope installation:

```bash
claude plugin uninstall veripower@chipweaver
```

Use `claude plugin disable veripower@chipweaver` and
`claude plugin enable veripower@chipweaver` to toggle it without uninstalling. Check a new session after
either operation. Uninstall removes registration; Claude Code may retain cached files.

## Check the integration

From a checkout:

```bash
claude plugin validate . --strict
claude plugin validate .claude-plugin/plugin.json --strict
python -m pytest -q tests/unit/test_adapter_context.py tests/unit/test_dispatch_context.py
```

These check plugin structure and adapter logic. To exercise the native parent
and child sessions with a scripted localhost Messages endpoint:

```bash
VERIPOWER_CLAUDE_TESTS=1 python -m pytest -q tests/unit/test_harness_runtime.py -k claude
```

These probes load the generated Git distribution through `--plugin-dir` and check parent/child
context, skill loading, explicit and default background launches, foreground
completion, launch failure, reminders and streaming-session lifetime. They also
verify that Claude Code blocks commands when its permissions deny Bash access.
To check installation and lifecycle behavior, inspect the registered
scope, installed version and actual loaded copy
in an isolated installation. See [testing](https://github.com/chipweaver/veripower/blob/956740970578be25fc61fe5d8e5b310433af6e7b/tests/README.md) for verification scope.

`hooks.json` configures installed plugin execution. `settings.json`, `CLAUDE.md` and
`hooks/` configure development sessions in this repository; installing the plugin does
not activate those project settings in another workspace.
