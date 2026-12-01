# VeriPower framework

This directory provides the shared schemas and runtime used by stage skills and
the orchestrator. This guide maps files to their responsibilities and consumers.

## Components

| Path | Responsibility | Main consumers |
|---|---|---|
| [references/schemas/envelope.schema.json](references/schemas/envelope.schema.json) | Shared stage-result envelope, composed into stage schemas through `$ref`. | Stage result schemas, `store.py` |
| [references/schemas/events/](references/schemas/events/) | Event schemas for the workspace's `events.jsonl`. | `store.py` |
| [references/prompts/stage-subagent.md.tpl](references/prompts/stage-subagent.md.tpl) | Background executor prompt template, rendered with the stage and workdir. | `design-flow` |
| [scripts/kernel.py](scripts/kernel.py) | CLI commands, dispatch arguments, outcome derivation and workspace updates. | `design-flow`, manual callers |
| [scripts/rules.py](scripts/rules.py) | Stage registry, artifact dependencies and engineering prerequisites. | `workflow.py`, `facts.py`, `schedule.py`, `store.py`, `kernel.py` |
| [scripts/configuration.py](scripts/configuration.py) | Declaration reading and workspace path resolution. | `kernel.py` |
| [scripts/workflow.py](scripts/workflow.py) | Target validation, saved selection, recorded work scope and dependency closure. | `configuration.py`, `facts.py`, `schedule.py`, `kernel.py` |
| [scripts/facts.py](scripts/facts.py) | Event queries, fingerprints, proof validity, input availability and signoff readiness. | `schedule.py`, `kernel.py` |
| [scripts/schedule.py](scripts/schedule.py) | Runnable candidates and next-action selection from required work and repair duties. | `kernel.py` |
| [scripts/store.py](scripts/store.py) | Event I/O, schema validation, input protection, workdir preparation and artifact publication. | `schedule.py`, `kernel.py` |

## Source entry points

Start with `kernel.main` for CLI routing and `configuration.load` for declaration
reading. `rules.RULES` defines stages; `workflow.selection` and `workflow.closure`
resolve the saved targets and their dependencies. `schedule.decide` selects the
next action, `facts.proof_valid` checks conclusion validity, and `store.promote`
publishes run outputs.

Command syntax is available through `kernel.py <verb> --help`. Commands return
JSON; inspect the response as well as the exit status, because a refused operation
can return `ok: false` with exit status 0. Argument and execution errors can exit
nonzero.

## Working with stage skills

Stage instructions, scripts and references live under [skills/](../skills/).
Stage CLIs write results using the shared envelope and their own result schemas.
[design-flow](../skills/design-flow/SKILL.md) uses the kernel to coordinate stages
and collect their outputs.

A stage is registered as a `Rule` in `rules.RULES`. Its input selectors determine
artifact producers and upstream repair owners; `requires` declares prerequisite
engineering conclusions. `FORWARD_PRIORITY` sets scheduling and collection
priority. Stage names also appear in the shared envelope's `stage` enum and the
specification's [requirement schema](../skills/specification/references/requirements.schema.json)
`judge` enum.
