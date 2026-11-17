"""CLI: `cert-check run [--namespace X]` (run JSON on stdout) and `cert-check serve` (HTTP API)."""

import argparse
import json
import sys

from . import logs
from .config import Config


def _kube():
    from .kube import Kube

    return Kube()


def main(argv=None, kube=None) -> int:
    p = argparse.ArgumentParser(prog="cert-check", description="Cluster Radar – kontrola certifikátů (spec 20)")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="jeden běh, JSON na stdout")
    r.add_argument("--namespace", "-n", default=None, help="jen Ingress/Gateway v tomto namespace")
    r.add_argument("--compact", action="store_true", help="JSON na jeden řádek")
    sub.add_parser("serve", help="HTTP API na portu $PORT (8080)")
    args = p.parse_args(argv)

    if args.cmd == "run":
        log = logs.setup(sys.stderr)  # stdout is reserved for the run JSON
        try:
            from . import runner

            cfg = Config.from_env()
            rr = runner.run(cfg, kube if kube is not None else _kube(), args.namespace)
        except Exception as e:
            log.error("run failed", extra={"fields": {"error": f"{type(e).__name__}: {e}"}})
            return 2
        json.dump(rr.run, sys.stdout, ensure_ascii=False, indent=None if args.compact else 2)
        sys.stdout.write("\n")
        return 0

    logs.setup(sys.stdout)
    import uvicorn

    from .api import Service, create_app

    cfg = Config.from_env()
    app = create_app(Service(cfg, kube if kube is not None else _kube()))
    uvicorn.run(app, host="0.0.0.0", port=cfg.port, log_config=None, access_log=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
