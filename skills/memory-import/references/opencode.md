# Memory import on OpenCode

Import only when OpenCode's built-in `home_memory` is enabled. If disabled, stop
without writing and explain that `experimental.home_memory: true` enables memory
and background maintenance. Only change this setting with the user's authorization.

Locate the shared workspace through the native `files` reference. Save memory under
`memory/`. Save project-specific notes only in `memory/projects/<name>/`.
Use the project name specified by the user. For the current project, take
`<name>` from the project root directory in this session.
