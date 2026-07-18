#!/usr/bin/env python3
"""Demo session runner - executes scripted actions and records a structured trace."""

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class DemoRunner:
    """Executes a demo session from an action script, recording a structured trace."""

    def __init__(self, script_path: Path, output_dir: Path):
        self.script_path = script_path
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.trace: dict[str, Any] = {
            "session_id": script_path.stem,
            "started_at": None,
            "finished_at": None,
            "status": "running",
            "script": str(script_path),
            "steps": [],
        }
        self.screenshots: list[Path] = []

    def _take_screenshot(self, step_name: str) -> Path | None:
        """Capture a screenshot to the output directory."""
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        filename = f"screenshot_{step_name}_{timestamp}.png"
        outpath = self.output_dir / filename

        # Try available screenshot tools in order
        for tool, args in [
            ("scrot", ["-o", str(outpath)]),
            ("import", ["-window", "root", str(outpath)]),
            ("gnome-screenshot", ["-f", str(outpath)]),
            ("maim", [str(outpath)]),
            ("xdotool", ["getactivewindow"]),  # just check availability
        ]:
            if subprocess.run(["which", tool], capture_output=True).returncode == 0:
                try:
                    subprocess.run([tool, *args], check=True, timeout=10, capture_output=True)
                    self.screenshots.append(outpath)
                    return outpath
                except Exception:
                    continue

        # Fallback: try PIL if available
        try:
            from PIL import ImageGrab

            img = ImageGrab.grab()
            img.save(str(outpath))
            self.screenshots.append(outpath)
            return outpath
        except ImportError:
            pass

        return None

    def _run_command(self, cmd: str, timeout: int = 30) -> dict[str, Any]:
        """Run a shell command and return results."""
        result = subprocess.run(
            cmd,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return {
            "returncode": result.returncode,
            "stdout": result.stdout[:10_000],
            "stderr": result.stderr[:10_000],
        }

    def _execute_action(self, action: dict[str, Any], step_index: int) -> dict[str, Any]:
        """Execute a single action and return the step trace."""
        action_type = action.get("type", "unknown")
        name = action.get("name", f"step_{step_index}")
        started_at = datetime.now(timezone.utc).isoformat()
        step: dict[str, Any] = {
            "index": step_index,
            "name": name,
            "type": action_type,
            "started_at": started_at,
            "status": "running",
        }

        try:
            if action_type == "command":
                cmd = action["command"]
                timeout = action.get("timeout", 30)
                result = self._run_command(cmd, timeout)
                step["output"] = result
                step["status"] = "ok" if result["returncode"] == 0 else "error"

            elif action_type == "screenshot":
                shot = self._take_screenshot(name)
                step["screenshot"] = str(shot) if shot else None
                step["status"] = "ok" if shot else "skipped"

            elif action_type == "type":
                text = action.get("text", "")
                # Try xdotool for actual typing; fall back to echo for demo
                try:
                    subprocess.run(
                        ["xdotool", "type", "--", text],
                        check=True,
                        timeout=10,
                        capture_output=True,
                    )
                    step["output"] = {"typed": text, "method": "xdotool"}
                except Exception:
                    step["output"] = {
                        "typed": text,
                        "method": "demo",
                        "note": "xdotool unavailable; text logged only",
                    }
                step["status"] = "ok"

            elif action_type == "click":
                x, y = action.get("x", 0), action.get("y", 0)
                button = action.get("button", 1)
                try:
                    subprocess.run(
                        ["xdotool", "mousemove", str(x), str(y), "click", str(button)],
                        check=True,
                        timeout=10,
                        capture_output=True,
                    )
                    step["output"] = {"x": x, "y": y, "button": button, "method": "xdotool"}
                except Exception:
                    step["output"] = {
                        "x": x,
                        "y": y,
                        "button": button,
                        "method": "demo",
                        "note": "xdotool unavailable; coordinates logged only",
                    }
                step["status"] = "ok"

            elif action_type == "wait":
                duration = action.get("duration", 1.0)
                time.sleep(duration)
                step["output"] = {"waited_seconds": duration}
                step["status"] = "ok"

            elif action_type == "assert":
                cmd = action.get("command", "true")
                result = self._run_command(cmd, timeout=action.get("timeout", 15))
                step["output"] = result
                step["status"] = "ok" if result["returncode"] == 0 else "fail"
                if result["returncode"] != 0:
                    step["error"] = f"Assertion failed: {cmd}"

            elif action_type == "script":
                # Nested sub-script
                sub_path = Path(action["path"])
                if not sub_path.is_absolute():
                    sub_path = self.script_path.parent / sub_path
                sub_runner = DemoRunner(sub_path, self.output_dir)
                sub_result = sub_runner.run()
                step["sub_session"] = sub_result["steps"]
                step["status"] = "ok" if sub_result["status"] == "ok" else "error"

            else:
                step["status"] = "unknown"
                step["error"] = f"Unknown action type: {action_type}"

        except Exception as exc:
            step["status"] = "error"
            step["error"] = str(exc)

        # Downgrade screenshot failures in headless environments to 'skipped'
        if action_type == "screenshot" and step.get("status") == "error":
            step["status"] = "skipped"
            step.setdefault("note", "")
            step["note"] += f" (no display available: {step.get('error', '')})"
            step.pop("error", None)

        step["finished_at"] = datetime.now(timezone.utc).isoformat()
        return step

    def run(self) -> dict[str, Any]:
        """Run the full demo session from the script file."""
        self.trace["started_at"] = datetime.now(timezone.utc).isoformat()

        with open(self.script_path) as f:
            script = json.load(f)

        actions = script.get("actions", [])
        self.trace["action_count"] = len(actions)

        for i, action in enumerate(actions):
            step = self._execute_action(action, i)
            self.trace["steps"].append(step)

            # Fail-fast on assertion failures if configured
            if step.get("status") == "fail" and script.get("fail_fast", False):
                self.trace["status"] = "failed"
                self.trace["message"] = f"Fail-fast at step {i}: {step.get('name', 'unknown')}"
                break

        # Determine overall status
        if self.trace["status"] != "failed":
            has_error = any(s["status"] in ("error", "fail") for s in self.trace["steps"])
            self.trace["status"] = "error" if has_error else "ok"

        self.trace["finished_at"] = datetime.now(timezone.utc).isoformat()
        self.trace["screenshots"] = [str(p) for p in self.screenshots]

        # Write trace to disk
        trace_path = self.output_dir / f"trace_{self.trace['session_id']}.json"
        with open(trace_path, "w") as f:
            json.dump(self.trace, f, indent=2, default=str)
        self.trace["trace_file"] = str(trace_path)

        print(f"Session {self.trace['status'].upper()} — {len(self.trace['steps'])} steps")
        print(f"Trace → {trace_path}")
        if self.screenshots:
            print(f"Screenshots → {len(self.screenshots)} saved to {self.output_dir}")

        return self.trace


def main():
    parser = argparse.ArgumentParser(
        description="Demo session runner — execute scripted actions and record a trace.",
    )
    parser.add_argument(
        "script",
        type=Path,
        help="Path to a JSON script file defining demo actions.",
    )
    parser.add_argument(
        "-o", "--output-dir",
        type=Path,
        default=Path("./demo-traces"),
        help="Directory to write trace output and screenshots. Default: ./demo-traces",
    )
    args = parser.parse_args()

    if not args.script.exists():
        print(f"Error: script not found: {args.script}", file=sys.stderr)
        sys.exit(1)

    runner = DemoRunner(args.script.resolve(), args.output_dir.resolve())
    result = runner.run()
    sys.exit(0 if result["status"] == "ok" else 1)


if __name__ == "__main__":
    main()
