"""CC4/CC5 must finish within CERT_CHECK_TIMEOUT_S even with hanging or very slow servers."""

import time

from cert_check import metrics, runner
from cert_check.config import Config
from conftest import H_EDGE as H, FakeKube, ingress, read_request, run_with, tls_secret


def st(tr):
    return {f["check"]: f["status"] for f in tr.findings}



def test_server_hangs_before_tls_respects_timeout(raw, pki):
    tr, dt = run_with(raw, pki, mode="hang", timeout=1.0)
    assert st(tr)["tls_match"] == "fail" and st(tr)["http_reachable"] == "fail"
    assert dt < 4, f"took {dt:.1f}s; timeout 1s per check"


def test_server_never_answers_http_respects_timeout(raw, pki):
    def silent(s):
        read_request(s)
        time.sleep(8)
    tr, dt = run_with(raw, pki, silent, timeout=1.0)
    assert st(tr)["http_reachable"] == "fail"
    assert dt < 4


def test_server_dribbles_bytes_slowly(raw, pki):
    """Slowloris-style server: one byte per 0.5 s. Per-recv timeout would never fire."""
    def slow(s):
        read_request(s)
        for b in b"HTTP/1.1 200 OK\r\n\r\n" * 10:
            s.sendall(bytes([b]))
            time.sleep(0.5)
    tr, dt = run_with(raw, pki, slow, timeout=1.0)
    print("dribble: status", st(tr)["http_reachable"], f"{dt:.1f}s")
    assert dt < 6, f"CC5 took {dt:.1f}s with timeout 1s"


def test_many_targets_run_time_bounded(raw, pki):
    """50 targets against a server that hangs: total time must stay ~ ceil(50/10) * (CC4+CC5 timeouts)."""
    crt, key = pki.cert([H])
    srv = raw(crt, key, mode="hang")
    ings = [ingress("web", f"i{i}", [{"hosts": [f"h{i}.test"], "secretName": "app-tls"}]) for i in range(50)]
    kube = FakeKube(ingresses=ings, secrets={("web", "app-tls"): tls_secret(crt)})
    cfg = Config(resolve={f"h{i}.test": "127.0.0.1" for i in range(50)}, timeout_s=0.5, concurrency=10,
                 interval_s=0, tls_port=srv.port)
    t0 = time.monotonic()
    rr = runner.run(cfg, kube)
    dt = time.monotonic() - t0
    print(f"50 hanging targets: {dt:.1f}s")
    assert len(rr.run["findings"]) == 250
    assert dt < 15
    txt = metrics.render(rr)
    samples = [ln.rsplit(" ", 1)[0] for ln in txt.splitlines() if ln and not ln.startswith("#")]
    assert len(samples) == len(set(samples))
