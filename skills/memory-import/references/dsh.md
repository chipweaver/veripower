# Memory import on DeepSeek Harness

Use the official AGENTS.md instruction chain and report the destination as persistent guidance.

For the current project, use its AGENTS.md discovered by the shipped standard preset.
DSH uses the Git root and session cwd. For explicitly requested user-wide guidance,
use `$DSH_HOME/AGENTS.md`, defaulting to `~/.dsh/AGENTS.md`.
