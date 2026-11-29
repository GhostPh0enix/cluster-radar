import json
import os
import stat
import sys

import pytest

from hubble_mcp.config import Config

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")


def flow_line(verdict="FORWARDED", src="frontend-1", dst="backend-1", sns="demo", dns="demo",
              port=8080, time="2026-11-23T10:00:00.123456789Z", reason=None, extra=None):
    flow = {
        "time": time,
        "verdict": verdict,
        "IP": {"source": "10.0.0.1", "destination": "10.0.0.2"},
        "l4": {"TCP": {"source_port": 43210, "destination_port": port}},
        "source": {"namespace": sns, "pod_name": src},
        "destination": {"namespace": dns, "pod_name": dst},
    }
    if reason:
        flow["drop_reason_desc"] = reason
    flow.update(extra or {})
    return json.dumps({"flow": flow, "node_name": "n", "time": time})


@pytest.fixture
def fake_hubble(tmp_path):
    """Factory for a fake `hubble` executable.

    It records its argv to args.json, prints `stdout`, writes `stderr`, exits `code`.
    """
    def make(stdout="", stderr="", code=0, sleep=0):
        script = tmp_path / "hubble"
        script.write_text(
            f"#!{sys.executable}\n"
            "import json, sys, time\n"
            f"json.dump(sys.argv[1:], open({str(tmp_path / 'args.json')!r}, 'w'))\n"
            f"time.sleep({sleep})\n"
            f"sys.stdout.write({stdout!r})\n"
            f"sys.stderr.write({stderr!r})\n"
            f"sys.exit({code})\n",
            encoding="utf-8",
        )
        script.chmod(script.stat().st_mode | stat.S_IXUSR)
        binary = script
        if os.name == "nt":
            # Windows neumí shebang: obal skript do .cmd, který ho spustí stejným Pythonem.
            binary = tmp_path / "hubble.cmd"
            # chcp 65001: další řádky cmd čte jako UTF-8 (cesty s diakritikou).
            binary.write_text(f'@chcp 65001 >nul\n@"{sys.executable}" "{script}" %*\n', encoding="utf-8")
        cfg = Config(hubble_bin=str(binary), relay="relay.test:80", timeout_s=3)
        return cfg

    make.args = lambda: json.load(open(tmp_path / "args.json"))
    return make
