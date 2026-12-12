"""Certificate helpers. Pure functions, no I/O. Works only with public certificates (tls.crt)."""

import math
from datetime import datetime, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes


class CertError(ValueError):
    pass


def load_chain(pem: bytes) -> list[x509.Certificate]:
    """All certificates from a PEM bundle (tls.crt may hold leaf + intermediates)."""
    try:
        certs = x509.load_pem_x509_certificates(pem)
    except ValueError as e:
        raise CertError(f"tls.crt nelze načíst jako PEM: {e}") from None
    if not certs:
        raise CertError("tls.crt neobsahuje žádný certifikát")
    return certs


def _is_ca(cert: x509.Certificate) -> bool:
    try:
        return bool(cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca)
    except x509.ExtensionNotFound:
        return False


def leaf(certs: list[x509.Certificate]) -> x509.Certificate:
    """The server certificate: first non-CA certificate, otherwise the first one."""
    for c in certs:
        if not _is_ca(c):
            return c
    return certs[0]


def fingerprint(cert: x509.Certificate) -> str:
    return "sha256=" + cert.fingerprint(hashes.SHA256()).hex().upper()


def load_der(der: bytes) -> x509.Certificate:
    return x509.load_der_x509_certificate(der)


def not_after(cert: x509.Certificate) -> datetime:
    return cert.not_valid_after_utc


def days_left(cert: x509.Certificate, now: datetime | None = None) -> int:
    """Whole days until notAfter, rounded down. Negative = expired."""
    now = now or datetime.now(timezone.utc)
    return math.floor((not_after(cert) - now).total_seconds() / 86400)


def san_dns_names(cert: x509.Certificate) -> list[str]:
    try:
        ext = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName)
    except x509.ExtensionNotFound:
        return []
    return [n.lower().rstrip(".") for n in ext.value.get_values_for_type(x509.DNSName)]


def _norm(host: str) -> str:
    return host.strip().lower().rstrip(".")


def host_matches(host: str, pattern: str) -> bool:
    """RFC 6125: `*.a.cz` matches `x.a.cz`, not `a.cz` nor `x.y.a.cz`. Case-insensitive.

    A wildcard host (e.g. from Ingress `*.a.cz`) matches only the identical wildcard SAN.
    """
    host, pattern = _norm(host), _norm(pattern)
    if host == pattern:
        return True
    if not pattern.startswith("*.") or host.startswith("*."):
        return False
    first, sep, rest = host.partition(".")
    return bool(sep and first) and rest == pattern[2:]


def host_in_san(host: str, cert: x509.Certificate) -> bool:
    return any(host_matches(host, p) for p in san_dns_names(cert))


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_self_signed(cert: x509.Certificate) -> bool:
    if cert.subject != cert.issuer:
        return False
    try:
        cert.verify_directly_issued_by(cert)
    except Exception:  # unsupported key type, bad signature, ...
        return False
    return True


def public_info(cert: x509.Certificate, source: str, now: datetime | None = None) -> dict:
    """Public certificate fields only (spec 21). Never PEM/DER, never a key, never Secret data.
    `source` = `server` (certificate from the TLS handshake) or `secret` (leaf from tls.crt)."""
    return {
        "subject": cert.subject.rfc4514_string(),
        "issuer": cert.issuer.rfc4514_string(),
        "san": san_dns_names(cert),
        "not_before": _iso(cert.not_valid_before_utc),
        "not_after": _iso(not_after(cert)),
        "days_left": days_left(cert, now),
        "serial": format(cert.serial_number, "X"),
        "sha256": cert.fingerprint(hashes.SHA256()).hex().upper(),
        "self_signed": is_self_signed(cert),
        "source": source,
    }
