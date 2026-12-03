# Durable agents smoke tests

Smoke tests for the durable-agents track demos, one run per framework (`crewai`,
`langgraph`, `strands`). The demo app listens on port 5601 and one demo runs at a time.

## What they need

- An `OPENAI_API_KEY` environment variable.
- A Diagrid login (`diagrid login`) or a `DIAGRID_API_KEY` environment variable. When the
  key is set it is used to log in first; otherwise your existing login is used as it is.

When either is missing, the scripts print `SKIP: <what is missing>` and exit 75, so
`run-all.sh` reports a SKIP and passes on a fork's pull request.

## What they do to your Diagrid org

Every run creates a throwaway project (`ci-durable-agents-local-<pid>`, or the name in
`CI_PROJECT_NAME`), makes it the current project, and deletes it again when the run ends,
also on failure, Ctrl+C or SIGTERM. The project that was current before the run is selected
again. Only the project the run created is deleted, never one matched by pattern. If
`CI_PROJECT_NAME` names a project that already exists, the run refuses it and deletes nothing.
If the org is at its project cap, the run fails with a message that names the cap as a
possible cause; delete a project and run again.

The delete is not guaranteed. SIGKILL, a power cut, or a failed delete call leave the project
behind, and a delete that fails prints a WARNING with the command to run by hand. A scheduled
sweeper elsewhere removes stale CI projects.

## Exit codes

A smoke script that cannot run exits 75 after printing `SKIP: <reason>`. `run-all.sh` shows it
as `SKIP` with the reason, not `PASS`. `project.sh --self-test` exits 0 on a skip.

## Running

```bash
bash tests/durable-agents/project.sh --self-test    # create and delete a project, nothing else
bash tests/durable-agents/run-all.sh                # every framework, demos 1 and 2
bash tests/durable-agents/run-all.sh --framework langgraph
```

`run-all.sh` skips a demo whose `smoke-demo<N>.sh` does not exist yet and says so.
Smoke scripts take the framework as their first argument and source `lib.sh`.
