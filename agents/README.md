# Dapr Agents demos

Demo apps for the Dapr University Dapr Agents track, in Python. They go from a single LLM call, through a durable agent that survives a restart, to agents started by pub/sub and agents orchestrated by a workflow.

In Instruqt the sandbox setup script prepares everything below for you. Use this guide to run the demos on your own machine.

## Source

The code is adapted from the [`quickstarts`](https://github.com/dapr/dapr-agents/tree/v1.1.1/quickstarts) of [dapr/dapr-agents](https://github.com/dapr/dapr-agents) at tag `v1.1.1` (Apache 2.0, the license headers are kept). Adaptations:

- one folder per demo, each with its own `pyproject.toml` (`dapr-agents==1.1.1` from PyPI) and `uv.lock`
- a `dapr.yaml` per demo, with the ports below
- the `llm-provider` component uses OpenAI (`gpt-4.1-mini`), with the key read from a secret store

## Prerequisites

- [Dapr CLI](https://docs.dapr.io/getting-started/install-dapr-cli/) 1.19.1 and a completed `dapr init --runtime-version 1.19.2` (Docker required, it starts Redis)
- Python 3.12 with [uv](https://docs.astral.sh/uv/)
- An OpenAI API key
- `lsof`, which the smoke-test scripts use to stop the demo apps

The shell commands below assume a POSIX shell (Git Bash, WSL, macOS or Linux). The track itself runs on a Linux sandbox.

## Set your OpenAI key

The `llm-provider` component reads the key from the `local-secret-store` component, which reads `agents/python/secrets.json`. That file is git-ignored. Create it from the template:

```bash
cd agents/python
cp secrets.json.example secrets.json
# Edit secrets.json and replace sk-... with your key. Never commit this file.
```

Dapr resolves the `secretsFile` path from each app's folder (`demoN-x/<app-id>/`), so `../../secrets.json` points to `agents/python/secrets.json`.

## Ports

Every demo uses the same ports, so run one demo at a time:

| App | App port | Dapr HTTP port |
|---|---|---|
| `llm-client`, `durable-agent`, `durable-agent-subscriber`, `workflow-llms`, `triage-agent` (first app of a demo) | 5501 (only the HTTP agents) | 3550 |
| `expert-agent` (demo 5) | 5502 | 3551 |
| `workflow` (demo 5) | none | 3552 |

## Demos

| Demo | Folder | App ID |
|---|---|---|
| 1. LLM client | `python/demo1-llm-client` | `llm-client` |

## Clean start

Every `DurableAgent` registers itself in the `agent-registry` state store (Redis keys `agents:*`), and a new agent loads the registered agents as tools. Run this before demos 2, 3 and 5 so agents of an earlier demo don't leak in:

```bash
docker exec dapr_redis sh -c "redis-cli --scan --pattern 'agents:*' | xargs -r redis-cli DEL"
```

The agents register again when they start. The smoke tests call the same command as `clean_start` in `tests/agents/lib.sh`.

## Demo 1: LLM client

A script that sends one prompt to the `llm-provider` component through the Dapr Conversation API. The app never sees the OpenAI key or endpoint: swap the component and the code stays the same.

```bash
cd agents/python/demo1-llm-client
dapr run -f .
```

The app prints one line, then exits. The sidecar keeps running until you press Ctrl+C.

```text
== APP - llm-client == Response:  I don't have access to real-time data, so I can't provide the current weather in London. ...
```

The wording varies, because the demo has no tools. The `Response:` prefix is what the smoke test checks.

## Smoke tests

They need an OpenAI key and skip with `SKIP: OPENAI_API_KEY not set` when it is missing. They write `agents/python/secrets.json` from the variable.

```bash
export OPENAI_API_KEY=sk-...
bash tests/agents/run-all.sh            # all demos
bash tests/agents/run-all.sh --demo 1   # one demo
```
