"""Runs the hubble CLI (observe only) and parses its JSON-lines output."""

import json
import subprocess

from .config import Config

STDERR_MAX = 500


class HubbleError(Exception):
    """Any failure of the hubble CLI call."""


def observe_argv(cfg: Config, filters: list[str]) -> list[str]:
    """Build the argv for `hubble observe`; values use the --flag=value form."""
    return [
        cfg.hubble_bin,
        "observe",
        f"--server={cfg.relay}",
        f"--timeout={min(5, cfg.timeout_s)}s",
        "--output=jsonpb",
        *filters,
    ]


def run_observe(cfg: Config, filters: list[str]) -> list[dict]:
    """Run observe and return the `flow` objects in output order."""
    argv = observe_argv(cfg, filters)
    try:
        proc = subprocess.run(
            argv, capture_output=True, text=True, timeout=cfg.timeout_s, check=False
        )
    except FileNotFoundError:
        raise HubbleError(f"hubble CLI not found: {cfg.hubble_bin}") from None
    except subprocess.TimeoutExpired:
        raise HubbleError(f"hubble observe timed out after {cfg.timeout_s}s") from None
    except OSError as e:
        raise HubbleError(f"cannot run hubble CLI: {e}") from None
    if proc.returncode != 0:
        detail = proc.stderr.strip()[:STDERR_MAX] or f"exit code {proc.returncode}"
        raise HubbleError(f"hubble observe failed: {detail}")
    return parse_flows(proc.stdout)


def parse_flows(stdout: str) -> list[dict]:
    """Extract flow objects; non-flow events (node_status, lost_events) are skipped."""
    flows = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            raise HubbleError("hubble returned invalid JSON") from None
        flow = obj.get("flow") if isinstance(obj, dict) else None
        if isinstance(flow, dict):
            flows.append(flow)
    return flows
