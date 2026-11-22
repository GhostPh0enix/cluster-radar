"""Test helpers: in-memory PKI, a local TLS/HTTP server, a fake Kubernetes adapter.

No cluster and no files in Git: certificates are generated on every test run, so they never expire.
"""

import socket
import socketserver
import ssl
import threading
from datetime import datetime, timedelta, timezone

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from cert_check.config import Config
from cert_check.kube import SecretInfo

NOW = datetime.now(timezone.utc)


def _name(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def _pem_key(k):
    return k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


class PKI:
    def __init__(self):
        self.ca_key = ec.generate_private_key(ec.SECP256R1())
        self.ca = (
            x509.CertificateBuilder().subject_name(_name("test-ca")).issuer_name(_name("test-ca"))
            .public_key(self.ca_key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(NOW - timedelta(days=365)).not_valid_after(NOW + timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(self.ca_key, hashes.SHA256())
        )
        self.ca_pem = self.ca.public_bytes(serialization.Encoding.PEM)

    def cert(self, sans, days=90, start_days_ago=1, wildcard_cn=None):
        """Returns (cert_pem, key_pem). `days` = days until notAfter, counted from now."""
        key = ec.generate_private_key(ec.SECP256R1())
        c = (
            x509.CertificateBuilder().subject_name(_name(wildcard_cn or sans[0])).issuer_name(self.ca.subject)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(NOW - timedelta(days=start_days_ago))
            .not_valid_after(NOW + timedelta(days=days, hours=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(s) for s in sans]), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .sign(self.ca_key, hashes.SHA256())
        )
        return c.public_bytes(serialization.Encoding.PEM), _pem_key(key)


@pytest.fixture(scope="session")
def pki():
    return PKI()


class TLSServer:
    """HTTPS server on 127.0.0.1:<random>. mode: http (answers `status`), reset (closes before TLS)."""

    def __init__(self, tmp_path, cert_pem, key_pem, status=200, mode="http"):
        self.status, self.mode = status, mode
        crt, key = tmp_path / f"srv-{id(self)}.crt", tmp_path / f"srv-{id(self)}.key"
        crt.write_bytes(cert_pem)
        key.write_bytes(key_pem)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(crt, key)
        outer = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                if outer.mode == "reset":
                    self.request.close()
                    return
                try:
                    s = ctx.wrap_socket(self.request, server_side=True)
                    s.settimeout(3)
                    buf = b""
                    while b"\r\n\r\n" not in buf:
                        chunk = s.recv(1024)
                        if not chunk:
                            return
                        buf += chunk
                    outer.last_request = buf.decode("latin-1")
                    s.sendall(f"HTTP/1.1 {outer.status} X\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())
                    s.close()
                except (OSError, ssl.SSLError):
                    pass

        socketserver.ThreadingTCPServer.allow_reuse_address = True
        self.srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
        self.srv.daemon_threads = True
        self.port = self.srv.server_address[1]
        self.last_request = None
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def tls_server(tmp_path):
    servers = []

    def make(cert_pem, key_pem, **kw):
        s = TLSServer(tmp_path, cert_pem, key_pem, **kw)
        servers.append(s)
        return s

    yield make
    for s in servers:
        s.close()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FakeKube:
    def __init__(self, ingresses=(), gateways=(), httproutes=(), secrets=None, fail=None):
        self.ingresses, self.gateways, self.httproutes = list(ingresses), list(gateways), list(httproutes)
        self.secrets = dict(secrets or {})
        self.fail = fail or {}  # e.g. {"ingresses": RuntimeError("403")}
        self.calls = []

    @staticmethod
    def _ns(items, namespace):
        return [i for i in items if namespace is None or i["metadata"].get("namespace") == namespace]

    def list_ingresses(self, namespace):
        self.calls.append(("ingresses", namespace))
        if "ingresses" in self.fail:
            raise self.fail["ingresses"]
        return self._ns(self.ingresses, namespace)

    def list_gateway_api(self, plural, namespace):
        self.calls.append((plural, namespace))
        if plural in self.fail:
            raise self.fail[plural]
        return self._ns(getattr(self, plural), namespace)

    def get_secret(self, namespace, name):
        v = self.secrets.get((namespace, name))
        if isinstance(v, Exception):
            raise v
        return v


def tls_secret(cert_pem, type_="kubernetes.io/tls"):
    return SecretInfo(type=type_, tls_crt=cert_pem)


def ingress(ns, name, tls):
    return {"metadata": {"namespace": ns, "name": name}, "spec": {"tls": tls}}


def cfg_for(server=None, resolve=None, timeout=2.0):
    return Config(resolve=resolve or {}, timeout_s=timeout, concurrency=4, interval_s=0,
                  tls_port=server.port if server else 443)
