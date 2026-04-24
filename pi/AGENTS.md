# AGENTS Guide

## Project Goal

Build a terminal-first "pi style" coding agent with:

- a Python backend runtime
- a local terminal interface
- a clear path from MVP to a richer coding assistant

The project should stay easy to run, easy to explain, and easy to extend.

## Responsibility Split

### Runtime

- Own the agent loop
- Implement the first four tools: `read`, `write`, `edit`, `bash`
- Persist sessions and event history
- Keep the runtime deterministic and testable

### Terminal Interface

- Own the local user experience
- Implement the Textual TUI
- Visualize tool calls and event flow clearly in terminal panels
- Restore and browse past sessions
- Stay lightweight and compatible with the runtime contract

## Current Phase

The current priority is the smallest runnable terminal agent.

- Runtime first: ship a reliable agent loop and the four core tools
- Terminal first: ship Textual TUI plus streamed event rendering
- Prefer functionality over breadth
- Keep the architecture ready for future provider integration

## Out of Scope For Now

Do not implement these unless the user explicitly changes the direction:

- sub-agents
- plan mode
- complex permission systems
- a new web UI

## Modification Principles

- Read the relevant files before editing
- Keep changes scoped to the current task
- Preserve clear runtime/UI boundaries
- Prefer simple, explicit implementations over abstract frameworks
- Avoid refactoring unrelated modules
- Update docs when behavior or setup changes
- Keep comments and project docs in English

## Testing And Validation

Every meaningful change should include the smallest useful validation.

- Runtime changes: run focused tests or endpoint checks
- Terminal changes: run CLI or TUI smoke verification
- Cross-cutting changes: verify tests and the terminal entrypoint still work
- When possible, validate the real user path, not just static compilation

Minimum expected commands:

```bash
python -m pytest backend/tests -q
python cli.py --help
```

## Terminal Implementation Priority

Build the terminal experience in this order:

1. A working chat loop
2. Textual multi-panel layout
3. Streamed event rendering
4. Session restore and navigation
5. Clear tool execution feedback

Do not over-invest in presentation before the core interaction loop works.

## Delivery Standard

When finishing a task, report:

- which files changed
- why the design was chosen
- how the work was validated
- what the next sensible step is
