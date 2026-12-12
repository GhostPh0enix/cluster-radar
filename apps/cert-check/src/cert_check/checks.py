"""Checks CC1–CC6 (spec 20), network-only variant for hosts outside the cluster (spec 21).
Each returns a finding dict (spec 01) plus data for later checks."""

import socket
import ssl
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from cryptography import x509

from . import certs
from .config import Config
from .discovery import Target

CHECKS = ["secret_present", "secret_validity", "dns_resolve", "tls_match", "http_reachable", "alert_present"]
MAX_RESULT = 2000

# getaddrinfo cannot be cancelled. Each lookup runs in its own daemon thread, so the timeout counts from
# the start of *this* lookup: hanging lookups for other hosts cannot delay it (no shared pool to saturate).
# A hung thread ends on its own when the system resolver gives up.


def _cut(s: str) -> str:
    return s if len(s) <= MAX_RESULT else s[: MAX_RESULT - 1] + "…"


def finding(t: Target, check: str, status: str, message: str, evidence=(), confidence: str | None = None) -> dict:
    if confidence is None:
        confidence = "low" if status == "error" else "high"
    return {
        "module": "cert-check",
        "check": check,
        "status": status,
        "confidence": confidence,
        "target": t.as_contract(),
        "message": message,
        "evidence": [
            {"source": src, "query": _cut(str(q)), "result": _cut(str(r))} for src, q, r in evidence
        ],
    }


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class CertData:
    leaf: x509.Certificate
    fingerprint: str
    not_after: datetime
    chain_len: int = 1


# --- CC1 ---------------------------------------------------------------------------------------

def cc1_secret_present(t: Target, kube) -> tuple[dict, CertData | None]:
    c = "secret_present"
    q = f"secret {t.secret_ref}"
    try:
        info = kube.get_secret(t.secret_namespace, t.secret_name)
    except Exception as e:  # API not reachable, RBAC, ...
        return finding(t, c, "error", f"Secret {t.secret_ref} nešlo načíst: {e}", [("k8s", q, str(e))]), None
    if info is None:
        return finding(t, c, "fail", f"Secret {t.secret_ref} neexistuje.", [("k8s", q, "NotFound")]), None
    if info.type != "kubernetes.io/tls":
        return finding(t, c, "fail", f"Secret {t.secret_ref} má typ {info.type or '?'}, ne kubernetes.io/tls.",
                       [("k8s", q, f"type={info.type}")]), None
    if not info.tls_crt:
        return finding(t, c, "fail", f"Secret {t.secret_ref} nemá čitelný klíč tls.crt.",
                       [("k8s", q + " tls.crt", "missing or not base64")]), None
    try:
        chain = certs.load_chain(info.tls_crt)
    except certs.CertError as e:
        return finding(t, c, "fail", f"Certifikát v Secretu {t.secret_ref} nejde načíst.",
                       [("k8s", q + " tls.crt", str(e))]), None
    lf = certs.leaf(chain)
    data = CertData(leaf=lf, fingerprint=certs.fingerprint(lf), not_after=certs.not_after(lf), chain_len=len(chain))
    return finding(t, c, "pass", f"Secret {t.secret_ref} existuje a obsahuje certifikát.",
                   [("k8s", q + " tls.crt", f"{data.fingerprint}, certifikátů v řetězci: {len(chain)}")]), data


# --- CC2 ---------------------------------------------------------------------------------------

def cc2_secret_validity(t: Target, cd: CertData, now: datetime | None = None,
                        source: str = "k8s", query: str | None = None) -> dict:
    """`source`/`query` of the evidence: the Secret by default, `tls` for a host outside the cluster
    (spec 21: validity is then taken from the server certificate)."""
    c = "secret_validity"
    now = now or datetime.now(timezone.utc)
    days = certs.days_left(cd.leaf, now)
    in_san = certs.host_in_san(t.host, cd.leaf)
    sans = certs.san_dns_names(cd.leaf)
    ev = [(source, query or f"secret {t.secret_ref} tls.crt notAfter, SAN",
           f"notBefore={_iso(cd.leaf.not_valid_before_utc)}, notAfter={_iso(cd.not_after)}, "
           f"days_left={days}, SAN={','.join(sans) or '-'}")]
    problems = []
    nb = cd.leaf.not_valid_before_utc
    if nb > now:
        problems.append(f"certifikát ještě neplatí (platí od {_iso(nb)})")
    if days < 0:
        problems.append(f"certifikát vypršel {_iso(cd.not_after)}")
    elif days < 7:
        problems.append(f"certifikát vyprší za {days} dní ({_iso(cd.not_after)})")
    if not in_san:
        problems.append(f"host {t.host} není v SAN")
    if problems:
        msg = "; ".join(problems)
        return finding(t, c, "fail", msg[0].upper() + msg[1:] + ".", ev)
    if days < 30:
        return finding(t, c, "warn", f"Certifikát vyprší za {days} dní ({_iso(cd.not_after)}).", ev)
    return finding(t, c, "pass", f"Certifikát platí ještě {days} dní a host je v SAN.", ev)


# --- CC3 ---------------------------------------------------------------------------------------

def _getaddrinfo(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    v4 = [str(i[4][0]) for i in infos if i[0] == socket.AF_INET]
    v6 = [str(i[4][0]) for i in infos if i[0] == socket.AF_INET6]
    return list(dict.fromkeys(v4 + v6))


def cc3_dns_resolve(t: Target, cfg: Config) -> tuple[dict, list[str]]:
    c = "dns_resolve"
    if t.host in cfg.resolve:
        ip = cfg.resolve[t.host]
        return finding(t, c, "pass", f"Host {t.host} je nastaven na {ip} (CERT_CHECK_RESOLVE).",
                       [("dns", f"CERT_CHECK_RESOLVE {t.host}", ip)]), [ip]
    q = f"getaddrinfo {t.host}"
    if t.host.startswith("*."):
        return finding(t, c, "fail", f"Wildcard host {t.host} nelze přeložit.", [("dns", q, "wildcard")]), []
    box: dict = {}

    def lookup():
        try:
            box["ips"] = _getaddrinfo(t.host, cfg.tls_port)
        except OSError as e:
            box["err"] = e

    th = threading.Thread(target=lookup, name=f"dns-{t.host}", daemon=True)
    th.start()
    th.join(cfg.timeout_s)
    if th.is_alive():
        return finding(t, c, "fail", f"Překlad hostu {t.host} vypršel.", [("dns", q, "timeout")]), []
    if "err" in box:
        return finding(t, c, "fail", f"Host {t.host} se nepřeloží.", [("dns", q, str(box["err"]))]), []
    ips = box.get("ips") or []
    if not ips:
        return finding(t, c, "fail", f"Host {t.host} se nepřeloží.", [("dns", q, "no addresses")]), []
    return finding(t, c, "pass", f"Host {t.host} se přeloží na {', '.join(ips)}.", [("dns", q, ", ".join(ips))]), ips


# --- network helpers ---------------------------------------------------------------------------

def _ctx() -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # spec 20: no chain verification; we compare fingerprints
    ctx.set_alpn_protocols(["http/1.1"])
    return ctx


def _connect(ip: str, port: int, host: str, timeout: float) -> ssl.SSLSocket:
    raw = socket.create_connection((ip, port), timeout=timeout)
    try:
        s = _ctx().wrap_socket(raw, server_hostname=None if host.startswith("*.") else host)
    except BaseException:
        raw.close()
        raise
    s.settimeout(timeout)
    return s


def _addr(ip: str, port: int) -> str:
    return f"[{ip}]:{port}" if ":" in ip else f"{ip}:{port}"


def _err(e: BaseException) -> str:
    return f"{type(e).__name__}: {e}" if str(e) else type(e).__name__


# --- CC4 ---------------------------------------------------------------------------------------

def server_cert(ip: str, t: Target, cfg: Config) -> x509.Certificate:
    """Leaf certificate the server sends for SNI = host. Raises OSError/ssl.SSLError, ValueError (no cert)."""
    with _connect(ip, cfg.tls_port, t.host, cfg.timeout_s) as s:
        der = s.getpeercert(binary_form=True)
    if not der:
        raise ValueError("server neposlal certifikát")
    return certs.load_der(der)


def cc4_tls_match(t: Target, ip: str, cd: CertData, cfg: Config) -> tuple[dict, x509.Certificate | None]:
    """Returns the finding and the server certificate (None if the handshake failed)."""
    c = "tls_match"
    q = f"handshake {_addr(ip, cfg.tls_port)} SNI={t.host}"
    secret_ev = ("k8s", f"secret {t.secret_ref} tls.crt", cd.fingerprint)
    try:
        srv = server_cert(ip, t, cfg)
    except (OSError, ssl.SSLError) as e:
        return finding(t, c, "fail", f"TLS handshake na {_addr(ip, cfg.tls_port)} selhal.",
                       [("tls", q, _err(e)), secret_ev]), None
    except ValueError:
        return finding(t, c, "fail", "Server neposlal certifikát.", [("tls", q, "no certificate"), secret_ev]), None
    srv_fp = certs.fingerprint(srv)
    ev = [("tls", q, f"{srv_fp}, notAfter={_iso(certs.not_after(srv))}"), secret_ev]
    if srv_fp != cd.fingerprint:
        return finding(t, c, "fail", "Služba vrací jiný certifikát, než je v Secretu.", ev), srv
    return finding(t, c, "pass", "Služba vrací certifikát ze Secretu.", ev), srv


def cc4_server_valid(t: Target, ip: str, cfg: Config,
                     now: datetime | None = None) -> tuple[dict, x509.Certificate | None]:
    """Spec 21, host outside the cluster: tls_match = the server returns a valid certificate for the host
    (dates and SAN; no Secret to compare with, no chain verification as in spec 20)."""
    c = "tls_match"
    now = now or datetime.now(timezone.utc)
    q = f"handshake {_addr(ip, cfg.tls_port)} SNI={t.host}"
    try:
        srv = server_cert(ip, t, cfg)
    except (OSError, ssl.SSLError) as e:
        return finding(t, c, "fail", f"TLS handshake na {_addr(ip, cfg.tls_port)} selhal.", [("tls", q, _err(e))]), None
    except ValueError:
        return finding(t, c, "fail", "Server neposlal certifikát.", [("tls", q, "no certificate")]), None
    sans = certs.san_dns_names(srv)
    ev = [("tls", q, f"{certs.fingerprint(srv)}, notBefore={_iso(srv.not_valid_before_utc)}, "
                     f"notAfter={_iso(certs.not_after(srv))}, SAN={','.join(sans) or '-'}")]
    problems = []
    if not certs.host_in_san(t.host, srv):
        problems.append(f"host {t.host} není v SAN")
    if srv.not_valid_before_utc > now:
        problems.append("certifikát ještě neplatí")
    if certs.not_after(srv) < now:
        problems.append("certifikát vypršel")
    if problems:
        return finding(t, c, "fail", f"Server vrací neplatný certifikát: {', '.join(problems)}.", ev), srv
    return finding(t, c, "pass", f"Server vrací platný certifikát pro host {t.host}.", ev), srv


# --- CC5 ---------------------------------------------------------------------------------------

def _http_status(ip: str, t: Target, cfg: Config) -> int:
    with _connect(ip, cfg.tls_port, t.host, cfg.timeout_s) as s:
        host_hdr = t.host if cfg.tls_port == 443 else f"{t.host}:{cfg.tls_port}"
        req = (f"GET / HTTP/1.1\r\nHost: {host_hdr}\r\nUser-Agent: cluster-radar-cert-check\r\n"
               "Accept: */*\r\nConnection: close\r\n\r\n")
        s.sendall(req.encode("ascii"))
        buf = b""
        # Whole answer within the timeout, not per recv(): a server sending 1 byte/s must not stall the run.
        deadline = time.monotonic() + cfg.timeout_s
        while b"\r\n" not in buf and len(buf) < 8192:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError("odpověď nepřišla celá v časovém limitu")
            s.settimeout(left)
            chunk = s.recv(1024)
            if not chunk:
                break
            buf += chunk
    line = buf.split(b"\r\n", 1)[0].decode("latin-1")
    parts = line.split(" ", 2)
    if len(parts) < 2 or not parts[0].startswith("HTTP/") or not parts[1].isdigit():
        raise ValueError(f"neplatná HTTP odpověď: {line[:100]!r}")
    return int(parts[1])


def cc5_http_reachable(t: Target, ip: str, cfg: Config) -> dict:
    c = "http_reachable"
    q = f"GET https://{t.host}/ via {_addr(ip, cfg.tls_port)}"
    try:
        status = _http_status(ip, t, cfg)
    except (OSError, ssl.SSLError, ValueError) as e:
        return finding(t, c, "fail", f"https://{t.host}/ není dostupný.", [("http", q, _err(e))])
    ev = [("http", q, f"HTTP {status}")]
    if status >= 500:
        return finding(t, c, "fail", f"https://{t.host}/ vrací chybu {status}.", ev)
    return finding(t, c, "pass", f"https://{t.host}/ odpovídá ({status}).", ev)


def skipped(t: Target, check: str, because: str) -> dict:
    return finding(t, check, "skip", f"Přeskočeno, protože neprošla kontrola {because}.")


def not_in_cluster(t: Target, check: str) -> dict:
    """Spec 21: host outside the cluster has no Secret and no cluster alert to check."""
    return finding(t, check, "skip", "Přeskočeno, host není v clusteru (žádný Ingress ani Gateway).")


SOURCE = {"secret_present": "k8s", "secret_validity": "k8s", "dns_resolve": "dns",
          "tls_match": "tls", "http_reachable": "http", "alert_present": "prometheus"}


# --- CC6 ---------------------------------------------------------------------------------------

def cc6_alert_present(t: Target, info) -> dict:
    """Spec 20, CC6: alert na vypršení existuje a pokrývá host. `info` = alerts.AlertInfo za celý běh."""
    c = "alert_present"
    if not info.configured:
        return finding(t, c, "skip", "Přeskočeno, PROMETHEUS_URL není nastavené.")
    if info.error:
        return finding(t, c, "error", "Pravidla alertů v Prometheu nejde načíst.",
                       [("prometheus", "/api/v1/rules?type=alert", info.error)], confidence="low")
    names = ", ".join(sorted({r["name"] for r in info.rules})) or "žádná"
    ev = [("prometheus", "/api/v1/rules?type=alert (pravidla nad metrikami expirace)", names)]
    if not info.rules:
        return finding(t, c, "fail", "Na vypršení certifikátu neexistuje žádný alert. Vypršení nikdo neuvidí.", ev)
    if info.own_rules:
        covered = t.host in info.covered_hosts
        ev.append(("prometheus", f'count by (host) (clusterradar_cert_not_after_timestamp_seconds{{host="{t.host}"}})',
                   "ano" if covered else "žádná data"))
        if covered:
            return finding(t, c, "pass", f"Alert na vypršení existuje a host má data ({names}).", ev)
        if not info.other_rules:
            return finding(t, c, "warn", "Alert existuje, ale metrika pro tento host zatím nemá data "
                           "(první běh, nebo Prometheus cert-check nescrapuje).", ev)
    return finding(t, c, "pass", f"Alert na vypršení existuje ({names}). Pokrytí tohoto hostu neověřeno.", ev,
                   confidence="medium")


def errored(t: Target, check: str, e: BaseException) -> dict:
    """Unexpected exception inside a check: the check could not be performed."""
    return finding(t, check, "error", f"Kontrolu nešlo provést ({type(e).__name__}).",
                   [(SOURCE[check], check, _err(e))])
