# tailnet-computer-agents

Tailnet-accessible computer-use agents — run scripted desktop actions on remote
nodes and capture structured execution traces.

## Quick start

```bash
# Run a demo session
./demo_runner.py scripts/demo-search.json

# Run health checks against a tailnet node
./demo_runner.py scripts/health-check.json

# Custom output directory
./demo_runner.py scripts/demo-search.json -o ./my-traces
```

## Supported action types

| type       | description                                           |
| ---------- | ----------------------------------------------------- |
| `command`  | Run a shell command, capture stdout/stderr/exit code  |
| `screenshot` | Grab the desktop (PIL / scrot / gnome-screenshot)  |
| `type`     | Type text (xdotool when available, logged otherwise)  |
| `click`    | Move and click mouse at x,y (xdotool)                 |
| `wait`     | Pause for N seconds                                   |
| `assert`   | Run a command and fail the step on non-zero exit      |
| `script`   | Run a nested sub-script                               |

All action failures (except screenshots in headless envs) are recorded as
`error` in the trace; assertions produce `fail` on non-zero exit.

## Trace output

Every run writes a structured JSON trace to `./demo-traces/` (overridable with
`-o`):

```
./demo-traces/
├── trace_demo-search.json      ← full step-by-step trace
└── screenshot_*.png             ← any captured screenshots
```

## Writing scripts

Demo scripts are JSON files with an `actions` array:

```json
{
  "name": "Example",
  "fail_fast": false,
  "actions": [
    {"type": "command", "name": "whoami", "command": "whoami"},
    {"type": "screenshot", "name": "desktop"},
    {"type": "assert", "name": "has_internet", "command": "ping -c1 1.1.1.1"}
  ]
}
```

## Project structure

```
.
├── demo_runner.py          # CLI entry point + runner implementation
└── scripts/
    ├── demo-search.json    # Example: browser/search-like flow
    └── health-check.json   # Example: tailnet node health checks
```
