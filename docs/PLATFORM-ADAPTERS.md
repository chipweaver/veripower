# Maintaining platform adapters

Use this map to find the implementation affected by a host change, connect it to the
shared workflow, and select evidence for an adapter update or a new platform.
Installation commands belong in each adapter's guide; test commands and verification
scope are described in [tests/README.md](../tests/README.md).

## Responsibilities

[design-flow](../skills/design-flow/SKILL.md) arranges task execution and collection
through the kernel's scheduling and evidence records. Adapters connect skill loading,
context, delegation, commands and completion to native host operations. The host
controls execution permissions. See the [architecture](ARCHITECTURE.md) and
[framework guide](../framework/README.md).

Background work proceeds through kernel dispatch, native executor launch and exit,
and kernel collection. A post-launch reminder prompts the orchestrator to schedule
other ready work.

## Implementation map

| Platform | Entry and implementation | Guide |
|---|---|---|
| Claude Code | [Manifest](../.claude-plugin/plugin.json); [.claude/hooks.json](../.claude/hooks.json), adapter.py and instructions.md | [Claude Code](../.claude/README.md) |
| Codex | [Native marketplace](../.agents/plugins/marketplace.json), [manifest](../.codex-plugin/plugin.json); [hooks.json](../.codex-plugin/hooks.json), adapter.py and instructions.md | [Codex](../.codex-plugin/README.md) |
| OpenCode v2 | [Package server export](../package.json), project discovery; [server.js](../.opencode/plugins/veripower/server.js) registers skills and session/tool hooks | [OpenCode](../.opencode/README.md) |
| DSH | [Package bundle/export](../package.json), [profile patch](../.dsh/cordis.patch.yml); [veripower.js](../.dsh/plugins/veripower.js) registers skills, prompt and tool context | [DSH](../.dsh/README.md) |
| OpenCode v1 | Separate opencode-v1 branch; flat .opencode/plugins/veripower.js, server export and native skills.paths | [v1 branch guide](https://github.com/chipweaver/veripower/blob/opencode-v1/.opencode/README.md) |

## Follow the changed behavior

| Concern | What to trace |
|---|---|
| Loading and context | Discovery, skill names, installed paths and references in both parent and independent child sessions |
| Delegation and scheduling | Independent context, foreground/background semantics, the actual launch event and reminder visibility |
| Completion and lifetime | What a wait operation establishes; executor and shell-job exit, cancellation, session lifetime and resumption |
| Permissions | Native acceptance and refusal, including child operations; engineering authorization remains in the shared skills |
| Installation lifecycle | Source versus cached copy, version/revision actually loaded, update, disable, removal and reinstallation |

## Select verification

| Question | Evidence and entry points |
|---|---|
| Does the adapter produce the right data? | [Host context](../tests/unit/test_host_context.py), [reminders](../tests/unit/test_dispatch_context.py), [registration](../tests/unit/test_platform_adapters.py) and relevant unit/contract checks |
| Does the native host execute it correctly? | [Claude/OpenCode/DSH probes](../tests/unit/test_platform_runtime.py), [Codex probes](../tests/unit/test_codex_runtime.py); drivers in [tests/runtime/](../tests/runtime/) |
| Does the agent use it correctly? | Real-model tasks; inspect delivered context and actions such as continued scheduling and collection after exit |
| Does the design workflow integrate? | Real EDA and task handoffs, repairs, current proofs and closure, using the task's original requirements |
| Does installation or recovery work? | Native lifecycle operations and fresh/resumed sessions; inspect actual loaded files as well as command results |

Choose checks for the affected behavior on the target platform and version. For a
hook change, inspect the delivered context as well as the flow's outcome. Review
editorial changes directly; test execution guidance with a real model or EDA run
when the affected behavior depends on it.

## Updating or adding an adapter

Read the shared skills and existing adapters, then trace each affected operation to
the target host's API and consumer. Keep engineering methods in shared skills and
host mappings in the adapter, following the
[development principles](../CONTRIBUTING.md#design-principles).

Update the platform guide and relevant test entry points. Record the reason, checks and
evidence limits, distinguishing plugin changes, design repairs and host observations.
Keep task and site data in experiment records, out of adapter defaults and acceptance rules.
