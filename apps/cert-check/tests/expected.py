"""Expected statuses for spec 20 T1–T9. Shared by test_gen_certs.py and e2e/check_e2e.py.
Checks not listed must be `pass`."""

DOMAIN = "cert-check.test"
CHECKS = ["secret_present", "secret_validity", "dns_resolve", "tls_match", "http_reachable"]

EXPECTED = {
    f"t1.{DOMAIN}": {},
    f"t2.{DOMAIN}": {"secret_validity": "warn"},
    f"t3.{DOMAIN}": {"secret_validity": "fail"},
    f"t4.{DOMAIN}": {"secret_validity": "fail"},
    f"t5.{DOMAIN}": {"secret_validity": "fail"},
    f"t6.{DOMAIN}": {"secret_present": "fail", "secret_validity": "skip", "tls_match": "skip"},
    f"t7.{DOMAIN}": {"tls_match": "fail"},
    "t8.invalid": {"dns_resolve": "fail", "tls_match": "skip", "http_reachable": "skip"},
    f"t9.{DOMAIN}": {"http_reachable": "fail"},
}


def compare(run: dict) -> list[str]:
    """Returns a list of problems (empty = OK)."""
    got: dict[str, dict[str, str]] = {}
    for f in run["findings"]:
        got.setdefault(f["target"]["host"], {})[f["check"]] = f["status"]
    problems = []
    for host, exp in EXPECTED.items():
        if host not in got:
            problems.append(f"{host}: target not found")
            continue
        for c in CHECKS:
            want, have = exp.get(c, "pass"), got[host].get(c)
            if want != have:
                ev = [f for f in run["findings"] if f["target"]["host"] == host and f["check"] == c]
                problems.append(f"{host} {c}: expected {want}, got {have} – {ev[0]['message'] if ev else ''}"
                                + (f" {ev[0]['evidence']}" if ev else ""))
    for host in got.keys() - EXPECTED.keys():
        problems.append(f"{host}: unexpected target")
    return problems
