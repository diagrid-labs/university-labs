# Dapr Agents demos

Demo apps for the Dapr University Dapr Agents track, in Python. They go from a single LLM call, through a durable agent that survives a restart, to agents started by pub/sub and agents orchestrated by a workflow.

In Instruqt the sandbox setup script prepares everything below for you. Use this guide to run the demos on your own machine.

## Source

The code is adapted from the [`quickstarts`](https://github.com/dapr/dapr-agents/tree/v1.1.1/quickstarts) of [dapr/dapr-agents](https://github.com/dapr/dapr-agents) at tag `v1.1.1` (Apache 2.0, the license headers are kept). Adaptations:

- one folder per demo, each with its own `pyproject.toml` (`dapr-agents==1.1.1` from PyPI) and `uv.lock`
- a `dapr.yaml` per demo, with the ports below
- ports changed from the upstream defaults (`AgentRunner.serve(port=5501)` in demo 2, 5501 and 5502 in demo 5)
- demos 4 and 5 list `python-dotenv` in their `pyproject.toml`, because their scripts import it
- demo 5: each agent gets its own registry team (`team_name="triage"` and `team_name="expert"`). Without it, every agent loads the other registered agents as tools, so the triage and expert agents call each other and the demo can loop until its 120 s timeout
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

Run one demo at a time, because they share the ports:

| Demo | App ID | App port | Dapr HTTP port |
|---|---|---|---|
| 1 | `llm-client` | none | 3550 |
| 2 | `durable-agent` | 5501 | 3550 |
| 3 | `durable-agent-subscriber` | none (streaming subscription) | 3550 |
| 4 | `workflow-llms` | none | 3550 |
| 5 | `triage-agent` | 5501 | 3550 |
| 5 | `expert-agent` | 5502 | 3551 |
| 5 | `workflow` | none | 3552 |

## Demos

| Demo | Folder | App ID |
|---|---|---|
| 1. LLM client | `python/demo1-llm-client` | `llm-client` |
| 2. Durable agent over HTTP | `python/demo2-durable-agent-http` | `durable-agent` |
| 3. Durable agent over pub/sub | `python/demo3-durable-agent-pubsub` | `durable-agent-subscriber` |
| 4. Workflow with LLM calls | `python/demo4-workflow-llm` | `workflow-llms` |
| 5. Workflow with agents | `python/demo5-workflow-agents` | `triage-agent`, `expert-agent`, `workflow` |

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

## Demo 2: durable agent over HTTP

A `DurableAgent` with one tool (`slow_weather_func`, which sleeps 5 seconds) served over HTTP by `AgentRunner.serve`. Each task runs as a Dapr workflow, so it survives a restart.

```bash
cd agents/python/demo2-durable-agent-http
dapr run -f .
```

In a second terminal, start a task and read its status with the `instance_id` that comes back:

```bash
curl -s -X POST localhost:5501/agent/run -H 'Content-Type: application/json' \
  -d '{"task": "What is the weather in London?"}'
curl -s localhost:5501/agent/instances/<instance_id>
```

What to look for: the `dapr run` window shows `Function name: slow_weather_func`, the tool result, then the answer. The status reaches `"runtime_status": "COMPLETED"` after about 10 seconds. The workflow is `dapr.agents.WeatherAgent.workflow`.

To see the durability, start a task, press Ctrl+C right after `Function name: slow_weather_func` appears, then run `dapr run -f .` again. The same instance finishes without a new request. The log starts at `slow_weather_func(tool)`, because the first LLM call is not repeated.

## Demo 3: durable agent over pub/sub

The same agent, started by a message on the `weather.requests` topic instead of an HTTP call. The app uses a streaming subscription, so it has no app port.

```bash
cd agents/python/demo3-durable-agent-pubsub
dapr run -f .
```

In a second terminal, publish a task:

```bash
dapr publish --publish-app-id durable-agent-subscriber --pubsub agent-pubsub \
  --topic weather.requests --data '{"task": "What is the weather in London?"}'
```

What to look for: the log shows `on-behalf-of durable-agent-subscriber(user):`, the `slow_weather_func` call and the answer, within about 10 seconds.

## Demo 4: workflow with LLM calls

A plain Dapr workflow, `analyze_topic`, with two activities (`create_outline` and `write_blog`) that each call the LLM.

```bash
cd agents/python/demo4-workflow-llm
dapr run -f .
```

What to look for: `Workflow started: <id>`, `Outline:` (printed twice, because the workflow body replays), then `Final Blog Post:` after about 15 seconds. The text is the raw `LLMChatResponse`, not plain prose. The app then exits and the sidecar keeps running until Ctrl+C.

## Demo 5: workflow with agents

The `support_workflow` calls two durable agents as child workflows: `triage_agent` (with a `get_customer_info` tool) and `expert_agent`. Three apps start from one `dapr.yaml`.

```bash
cd agents/python/demo5-workflow-agents
dapr run -f .
```

What to look for: `Workflow started: <id>` and `Function name: get_customer_info` from the triage agent, then `Triage result:` and `Recommendation:` from the `workflow` app, and `Final Recommendation:` after about 20 seconds. The Dapr Dev Dashboard lists the parent and exactly two child workflows.

If you interrupt this demo or it times out, unfinished (`RUNNING`) agent workflows resume the next time the apps start and can disturb the next run. Run the clean start below, then purge them while the apps are running:

```bash
for app in triage-agent expert-agent workflow; do
  for id in $(dapr workflow list -a "$app" -s RUNNING -o ids); do
    dapr workflow purge -a "$app" "$id" --force
  done
done
```

## Smoke tests

They need an OpenAI key and skip with `SKIP: OPENAI_API_KEY not set` when it is missing. They write `agents/python/secrets.json` from the variable.

```bash
export OPENAI_API_KEY=sk-...
bash tests/agents/run-all.sh            # all demos
bash tests/agents/run-all.sh --demo 1   # one demo
```
