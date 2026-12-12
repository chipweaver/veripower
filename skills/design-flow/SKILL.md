---
name: design-flow
description: Use when progressing IC design through tasks, checking workspace status, or routing rework decisions; not for single-task execution or artifact authoring.
---

# Design Flow

Coordinate engineering tasks, rework and delivery through
`python3 <skill>/../../framework/scripts/kernel.py`, written `kernel.py` below.
`<skill>` is this skill's directory; `{workspace}` contains `events.jsonl`,
`intent/brainstorm.md` and the task trees.

The kernel owns events and scheduling. Task executors own their workdir artifacts and close
through the task CLI, whether running in this conversation or in a subagent. While orchestrating,
use the kernel rather than editing events or task results directly. Inspect source when needed
to understand an operation.

Use `kernel.py status --workspace {workspace}` to check current status. Command arguments are available
through `kernel.py <command> --help`.

## Run the work

Use or create a YAML declaration with `workspace` and `targets` for the task,
and submit it with `kernel.py apply --config <file>`. `targets` lists required
task conclusions; the engine supplies prerequisites and reuses valid evidence.
Use the returned absolute workspace for subsequent commands.

Keep the task's targets until completion. Resume existing work from the saved
selection; after completion, apply new targets to continue in the same workspace.

Run the kernel loop:

```text
loop:
  a = kernel.py decide --workspace {workspace} [--wake <rule>:<run>] [--closing]
  execute(a)  # actions below; launching a background executor does not wait for it
  if a.action == DONE: finish
```

For `DISPATCH`, invoke the returned `dispatch_args` through the kernel CLI. The response prepares
the workdir and identifies the executor; it does not start that executor.

| `execution` | Start the work |
|---|---|
| `main-thread` | Invoke the returned skill in this conversation, acting as that task's executor. |
| `subagent` | Render [the task prompt](../../framework/references/prompts/task-subagent.md.tpl) with the accepted workspace and returned rule, skill and workdir; launch an independent background executor with that prompt through the adapter. |

Skill names are bare task names. The adapter maps skill loading and delegation to the
native tools of the current agent harness.

After launching a background executor, query `decide` again so other ready work can proceed.
Confirm executor exit through the harness before waking or reaping its run; a result file or `YIELD`
does not establish exit. Once it exits, pass `--wake <rule>:<run>` to `decide`, including when it
left no result. Carry out the returned action:

- `REAP`: run `kernel.py reap --workspace {workspace} --rule <rule> --run <run>`, then query again.
  Reap uses that run's result; an absent result is handled as an incomplete execution.
- `YIELD`: report the running work and wait for an executor completion before resuming.
- `ESCALATE`: address the reported blocker under the authorization below, then query `decide`
  again. Wait when needed information or a reserved human decision is unavailable.
  `kernel.py diagnose` records a later addition or correction to repair ownership;
  `--supersedes` identifies the diagnosis being replaced.
- `DONE`: deliver the conclusions and complete any acceptance in scope, as described below.

A failed CLI operation remains incomplete until its reported cause is resolved.

## Decisions and authorization

Follow the user's actual authorization. For a reserved decision, present the specific choice,
evidence and unresolved issues, then wait. Within explicit delegation, decide and act in scope.
A refusal remains binding. Execution permissions from the harness are separate from authorization
to make engineering decisions.
For `diagnose` and `signoff`, `--provenance` identifies the decision maker and authorization;
`--reason` gives the engineering grounds.

For artifact changes, `kernel.py consequences --workspace {workspace} --paths <path…>` shows which
valid proofs the change would invalidate.

## Completion and acceptance

Report what the delivered evidence establishes and any remaining limits. Recheck concrete issues
through the responsible task and existing repair flow. Completion requires separate approval
only when the task reserves that decision.

When the task calls for a recorded acceptance, use `decide --closing` to check the current
conclusions and delivered artifacts. Present the returned basis, follow the authorization above,
and record acceptance with:

```bash
kernel.py signoff --workspace {workspace} --provenance "<decision maker and authorization>" \
  --reason "<basis for accepting this delivery>"
```

The record applies to the accepted evidence. New task conclusions need a new acceptance when
that is in scope; repeating collection of unchanged evidence does not. An acceptance record does
not establish a missing technical fact or resolve a failed check.
