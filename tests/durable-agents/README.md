# Durable agents smoke tests

Smoke tests for the durable-agents track demos, one run per framework (`crewai`,
`langgraph`, `strands`). The demo app listens on port 5601 and one demo runs at a time.

## What they need

- An `OPENAI_API_KEY` environment variable.
- A Diagrid login (`diagrid login`) or a `DIAGRID_API_KEY` environment variable. When the
  key is set it is used to log in first; otherwise your existing login is used as it is.

When either is missing, the scripts print `SKIP: <what is missing>` and exit 0, so
`run-all.sh` passes on a fork's pull request.

## What they do to your Diagrid org

Every run creates a throwaway project (`ci-durable-agents-local-<pid>`, or the name in
`CI_PROJECT_NAME`), makes it the current project, and deletes it again when the run ends,
also on failure or Ctrl+C. The project that was current before the run is selected again.
Only the project the run created is deleted, never one matched by pattern. If the org is at
its project cap, the run fails with a message that says so; delete a project and run again.

## Running

```bash
bash tests/durable-agents/project.sh --self-test    # create and delete a project, nothing else
bash tests/durable-agents/run-all.sh                # every framework, demos 1 and 2
bash tests/durable-agents/run-all.sh --framework langgraph
```

`run-all.sh` skips a demo whose `smoke-demo<N>.sh` does not exist yet and says so.
Smoke scripts take the framework as their first argument and source `lib.sh`.
