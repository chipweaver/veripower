# VeriPower on Claude Code

VeriPower uses Claude Code's native plugin discovery, skills and subagents.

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
scheduling reminder to its result. Claude Code controls execution permissions.
The files `.claude/settings.json`, `.claude/CLAUDE.md` and `.claude/hooks/`
configure development sessions in this repository.

For programmatic runs with long background work, keep a streaming-input session
open until its executors finish. Closing stdin starts Claude Code's bounded
background wait; see the native [session lifecycle](https://code.claude.com/docs/en/headless#background-tasks-at-exit).

To test a local checkout, see the [Claude Code checks](../tests/README.md#claude-code).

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
