"""CC3: a hanging resolver for some hosts must not cause false DNS failures for other hosts.

getaddrinfo cannot be cancelled, so a timed-out lookup keeps its thread busy until the system resolver gives up.
With a shared thread pool these hung threads fill the pool and healthy lookups wait in the queue until they
time out too. The test fails on such an implementation."""

import time
from concurrent.futures import ThreadPoolExecutor

from cert_check import checks
from cert_check.config import Config
from cert_check.discovery import Target


def test_hanging_dns_does_not_cause_false_failures(monkeypatch):
    def fake(host, port):
        if host.startswith("slow"):
            time.sleep(6)
            raise OSError("timeout")
        return ["127.0.0.1"]

    monkeypatch.setattr(checks, "_getaddrinfo", fake)
    cfg = Config(timeout_s=0.5, concurrency=10, interval_s=0)
    hosts = [f"slow{i:03}.test" for i in range(80)] + [f"fast{i}.test" for i in range(10)]

    def status(host):
        return checks.cc3_dns_resolve(Target("Ingress", "w", "x", host, "w", "s"), cfg)[0]["status"]

    with ThreadPoolExecutor(cfg.concurrency) as pool:
        res = list(pool.map(status, hosts))
    assert res[:80] == ["fail"] * 80
    assert res[80:] == ["pass"] * 10, f"false DNS failures for healthy hosts: {res[80:]}"
