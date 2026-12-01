# Testing VeriPower

Choose tests by the behavior a change could affect. Contribution guidance lives in
[CONTRIBUTING.md](../CONTRIBUTING.md#development-and-validation).
The [platform adaptation map](../docs/PLATFORM-ADAPTERS.md) connects these checks
to the adapter implementations and shared workflow responsibilities.

| Location | Purpose |
|---|---|
| `unit/` | Code behavior, including CLI and adapter integration tests |
| `contracts/` | Consistency across declarations, files and documented commands |

Contract checks may invoke code, for example to verify a documented CLI command.
Prefer exercising the shipped producer over reproducing its logic in a test. Review
prose quality directly; assertions about wording do not establish agent behavior.

## Run

```bash
python -m pytest tests/unit/ tests/contracts/
pre-commit run --all-files
```

Stage composition is exercised by `unit/test_workflow.py` through the shipped
engine, stage schemas and publisher, including real CLI subprocesses. Existing
full-pipeline scenarios explicitly select all stages through `workflow_helpers.py`;
the production engine has no implicit full-flow configuration.

`unit/test_model_observations.py` checks completion from successful kernel replies,
including repeated queries, evidence reuse and redispatch.

Native Codex runtime checks are opt-in:

```bash
VERIPOWER_CODEX_TESTS=1 python -m pytest -q tests/unit/test_codex_runtime.py
```

These use a local Codex app-server with scripted responses to test host mechanics.
See [Codex setup](../.codex-plugin/README.md) for the adapter's verification scope.
Other tests may also require optional local tools; inspect skips when interpreting
a run.

OpenCode 2 native checks use a packed plugin and a scripted localhost provider:

```bash
VERIPOWER_OPENCODE_TESTS=1 python -m pytest -q tests/unit/test_platform_runtime.py -k opencode
```

Set `VERIPOWER_OPENCODE_BIN` when using a separate OpenCode 2 binary. These checks
cover installed skills, fresh child context, background completion, scheduling reminders
and host command refusal. DeepSeek native checks use published 0.2.2-rc.5 packages;
set `VERIPOWER_DSH_NODE_MODULES` to their `node_modules` directory and run the same
file with `-k dsh`. They cover skill registration, scoped prompt assembly and native
post-execution decisions through the native tool executor.

Claude Code uses a scripted localhost Messages endpoint to check parent/child
skill loading, explicit/default background launches, foreground completion,
failed launches, scheduling reminders, host command refusal and streaming-session
lifetime:

```bash
VERIPOWER_CLAUDE_TESTS=1 python -m pytest -q tests/unit/test_platform_runtime.py -k claude
```

Model and EDA experiments are manual checks outside the default pytest run.
Run `npm ci` first for the JavaScript adapter dependencies.
Use the target platform for platform claims, and report unrun checks explicitly.

The opt-in tests above cover the listed host mechanics. Add targeted checks for
behavior affected by a change that existing tests do not exercise. Lifecycle checks
verify registrations and actual installed revisions after relevant operations,
such as update, disable, removal and reinstallation. Execution and recovery checks
may involve concurrent tasks, delegated review, restart recovery or controlled
failures. The native DeepSeek test sends the adapter's deferred context through
the current session-format writer.

Shared helpers live in `skills_source.py`; fixtures live beside the tests that use them.

Report parser fixtures isolate tool syntax and measurement semantics. They do not
encode a benchmark design or set acceptance thresholds from its measurements.

Use controlled tool responses to test routing and error propagation through the
shipped entrypoints. Keep native report fragments needed for syntax and unit
handling; archive full design experiments separately.
