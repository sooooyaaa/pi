# Pi Terminal Coding Agent

A terminal-first "pi style" coding agent implemented in Python.

The project focuses on a clean local runtime that is easy to run, easy to explain in interviews, and easy to extend toward a more capable coding assistant.

## Project summary

This repository delivers a terminal coding agent with:

- interactive terminal chat
- Textual multi-panel TUI
- session-based task history and resume
- real-model-backed agent loop
- four core coding tools: `read`, `write`, `edit`, `bash`
- local JSON session persistence
- AGENTS.md context loading
- stdio MCP server integration

## Feature list

### Terminal runtime

- Textual multi-panel terminal UI
- `/new`, `/sessions`, `/use`, `/show`, `/mcp`, `/help`, `/exit`
- one-shot execution with `--prompt`
- session auto-creation when the first prompt is sent
- streamed event output in the terminal

### Core runtime

- minimal agent loop: model -> tool -> model -> final answer
- unified `pi_ai` model adapter for OpenAI-compatible providers
- structured tool registry with JSON schemas
- built-in tools: `read`, `write`, `edit`, `bash`
- stdio MCP server loading from local configuration
- local JSON-based session persistence in `backend/data/sessions/`
- AGENTS.md upward lookup and system-context injection

## Architecture

```text
Terminal CLI
|
|-- tui.py
|    - Textual multi-panel interface
|    - session / event / context panes
|
|-- terminal.py
|    - shared terminal rendering helpers
|    - one-shot prompt formatting
|
`-- runtime.py
     - workspace/session resolution
     - service construction

Agent runtime
|
|-- realtime/
|    - session-scoped orchestration
|    - event envelopes used by CLI/TUI rendering
|
|-- agent_core/
|    - runner
|    - session assembly
|    - event generation
|
|-- pi_ai/
|    - OpenAI-compatible adapter
|
|-- tools/
|    - read
|    - write
|    - edit
|    - bash
|
|-- mcp/
|    - stdio MCP client
|    - external tool adapters
|
|-- sessions/
|    - JSON persistence
|    - session summaries
|
`-- context_loader.py
     - AGENTS.md discovery
     - bounded context injection
```

## Repository structure

```text
backend/
  app/
    agent_core/
    mcp/
    pi_ai/
    realtime/
    sessions/
    skills/
    tools/
    runtime.py
    terminal.py
    tui.py
    context_loader.py
  data/
    sessions/
  tests/
  requirements.txt
cli.py
scripts/
  dev.py
  check.py
README.md
AGENTS.md
```

## Quick start

### 1. Install dependencies

```bash
pip install -r backend/requirements.txt
```

### 2. Configure the model provider

Copy `backend/.env.example` to `backend/.env` and fill in a valid OpenAI-compatible configuration before starting the runtime.

### 3. Optional: configure MCP servers

Copy `backend/mcp_servers.example.json` to `backend/mcp_servers.json` and enable the servers you want to expose to the agent.

The current MCP support is intentionally scoped to local stdio servers and the `tools/list` + `tools/call` workflow.

### 4. Start the terminal agent

From the repository root:

```bash
python scripts/dev.py
```

Or run the CLI directly:

```bash
python cli.py
```

Useful one-shot variants:

```bash
python cli.py --prompt "read README.md"
python cli.py --list-sessions
python cli.py --list-mcp
```

## Terminal commands

Inside the interactive terminal:

- `/help` show the command list
- `/new [title]` create a new session
- `/sessions` list saved sessions
- `/use <session_id>` switch to an existing session
- `/show` display the active session summary
- `/mcp` show enabled MCP servers and tools
- `/exit` quit the terminal

Any non-command input is sent to the agent as a user message.

## Demo flow

### Suggested prompts

Use these prompts in the terminal to demonstrate the full loop:

```text
read README.md
write scratch/demo.py ::: print("hello from pi")
edit scratch/demo.py ::: hello from pi ::: hello from the coding agent
bash python scratch/demo.py
```

### What the demo shows

- interactive terminal conversation
- multi-panel TUI with sessions, conversation, events, and context
- streamed loop events such as `model_start` and `tool_call_end`
- file previews and diffs rendered inline after file tools
- bash command output rendered inline after shell tools
- session save and resume through `/sessions` and `/use`

## Implemented in the current version

- terminal-first coding agent workflow
- Textual multi-panel TUI as the only interactive shell
- local session persistence and restore
- AGENTS.md context loading
- OpenAI-compatible model adapter
- stdio MCP integration with discoverable external tools
- four core tools: `read`, `write`, `edit`, `bash`

## Not implemented yet

- sub-agents
- plan mode
- non-stdio MCP transports
- approval workflow for risky tool actions
- production auth / permissions / multi-user isolation
- deployment packaging and observability stack

## Session storage

Sessions are stored as JSON files under `backend/data/sessions/`.

Each session file contains:

- user / assistant / tool messages
- event timeline
- timestamps
- loaded context files
- workspace root information

## Environment variables

- `PI_WORKSPACE_ROOT`
- `PI_SESSIONS_DIR`
- `PI_MCP_CONFIG`
- `OPENAI_API_KEY`
- `OPENAI_BASE_URL`
- `MODEL_NAME`

Example files:

- `backend/.env.example`
- `backend/mcp_servers.example.json`

## Design choices

- The first version intentionally keeps the tool set small: `read`, `write`, `edit`, `bash`.
- Session persistence uses local JSON files because that is simple, transparent, and easy to debug in an MVP.
- MCP integration is currently limited to local stdio servers, which keeps the implementation simple and testable.
- The Textual TUI is the single interactive experience, which keeps the runtime easier to explain and less confusing to operate.
- The current terminal output favors clarity over heavy styling; event names, file previews, diffs, and bash output are rendered in simple panels first.

## Roadmap

Near-term:

- improve tool-call reasoning prompts
- add richer terminal rendering for long diffs and bash output
- add session renaming and better session summaries

Later:

- permission gates for write / bash
- multi-provider model routing
- structured run replay and export
- richer MCP transports, approvals, and tool introspection
- more polished TUI widgets for diff and bash history

## Validation

Recommended validation command:

```bash
python scripts/check.py
```

Manual equivalents:

```bash
python -m pytest backend/tests -q
python cli.py --help
```

## License and usage note

This repository is designed as a learning project, portfolio project, and interview-ready terminal coding-agent demo rather than a production-ready autonomous development platform.
