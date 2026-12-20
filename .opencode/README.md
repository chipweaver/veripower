# VeriPower on OpenCode

The adapter uses OpenCode 2's native plugin API, skills, background subagents and
completion notifications.

## Install

Install a package plugin into OpenCode's global configuration through its CLI:

```bash
opencode plugin add @chipweaver/veripower
```

A bare package name installs the registry's current release.
Use `@chipweaver/veripower@latest` only to opt into following updates automatically;
use an exact version for reproducible experiments.

For a working copy, run `npm ci` in the checkout and launch OpenCode there. It
discovers `.opencode/plugins/veripower/server.js`. Use either the package installation
or the project plugin for a session, as described in the
[native plugin guide](https://opencode.ai/v2/docs/plugins).

In a session where the plugin has loaded, ask the agent to list VeriPower skills.
With reviewed requirements at `{workspace_dir}/intent/brainstorm.md`, run `design-flow`
for the workspace's absolute path. Use `brainstorm` in a separate session first when
requirements need discussion.

See the [User Guide](../docs/USER-MANUAL.md) for task preparation and continuation,
and the [EDA environment guide](../docs/eda-env.md) for Python, tools, licenses and libraries.

## Runtime behavior

The adapter registers shared skills through `ctx.skill.transform`, with IDs
such as `veripower:synthesis`. Each skill retains its installed file location
and references. Session context supplies native tool mappings to parents and
children: `skill` loads an ID, `subagent` starts an independent background executor, and
`shell` runs commands.

After a native subagent starts, the adapter adds a scheduling reminder for the
VeriPower orchestrator. It uses the tool's completion hook; command text and stdout
are not parsed. The adapter leaves OpenCode's permission settings unchanged.
The shared kernel and skills own routing and evidence.

To test a local checkout, see the [OpenCode v2 checks](../tests/README.md#opencode-v2).

## Update, disable or remove

Collect active task executors before updating or removing the plugin.

Use the CLI to check and update installed package plugins:

```bash
opencode plugin check
opencode plugin update @chipweaver/veripower
```

The package target identifies the configured installation. Local directory
plugins are maintained by updating their source files, not through the package
update command.

OpenCode reloads changes under watched configuration directories. Changes to
unwatched local dependencies can require restarting OpenCode. After changing
the adapter, check the active plugin and its skills in a fresh session so the
loaded paths and context correspond to the intended revision. See the native
[reload rules](https://opencode.ai/v2/docs/plugins#reload).

To disable an installed plugin, append `"-veripower"` to the `plugins` array.
Remove that entry to re-enable it. To uninstall the package:

```bash
opencode plugin remove @chipweaver/veripower
```

For a local plugin, remove its configured path or remove it from the discovery
directory, according to how it was loaded. Check a fresh session after disabling
or removing the plugin: VeriPower skills should be absent. Downloaded package
files can remain cached after removal.
