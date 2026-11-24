"""Generátor self-signed certifikátů pro cert scénáře (C01–C07). Běží jako Job v image cert-check
(má cryptography a kubernetes). Platnost se počítá od teď, proto se certifikáty negenerují do Gitu:
v Gitu nejsou žádné klíče a "vyprší za 10 dní" platí pořád. Job běží při každém syncu ArgoCD.

Jen Secrety v namespace scn-cert. cert-manager se nepoužívá (scénáře mají být mimo něj).
"""

from __future__ import annotations

import base64
import os
from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from kubernetes import client, config

NAMESPACE = os.environ.get("NAMESPACE", "scn-cert")
SUFFIX = os.environ.get("HOST_SUFFIX", "78-128-235-166.sslip.io")
NOW = datetime.now(timezone.utc)
DAY = timedelta(days=1)


def host(name: str) -> str:
    return f"{name}.{SUFFIX}"


# Secret -> (SAN, platnost od, platnost do)
CERTS = {
    "cc-ok-tls": (host("cc-ok"), NOW - DAY, NOW + 90 * DAY),                       # C00 kontrolní vzorek
    "cc-expiring-tls": (host("cc-expiring"), NOW - 80 * DAY, NOW + 10 * DAY),       # C01 warn
    "cc-expired-tls": (host("cc-expired"), NOW - 91 * DAY, NOW - 2 * DAY),          # C02 fail
    "cc-wrongsan-tls": ("shop.example.com", NOW - DAY, NOW + 90 * DAY),             # C03 host není v SAN
    "cc-mismatch-tls": (host("cc-mismatch"), NOW - DAY, NOW + 90 * DAY),            # C04 co vrací Gateway
    "cc-mismatch-legacy-tls": (host("cc-mismatch"), NOW - 200 * DAY, NOW + 60 * DAY),  # C04 co tvrdí Ingress
    "cc-503-tls": (host("cc-503"), NOW - DAY, NOW + 90 * DAY),                      # C05 backend bez endpointů
    "cc-nodns-tls": ("cc-nodns.cluster-radar.invalid", NOW - DAY, NOW + 90 * DAY),  # C07 host se nepřeloží
    # C06 Secret cc-nosecret-tls schválně neexistuje.
}


def make_cert(san: str, not_before: datetime, not_after: datetime) -> tuple[bytes, bytes]:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, san),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Cluster Radar scenarios")])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(not_before)
        .not_valid_after(not_after)
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(san)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    crt = cert.public_bytes(serialization.Encoding.PEM)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption())
    return crt, pem


def main() -> None:
    config.load_incluster_config()
    api = client.CoreV1Api()
    for name, (san, nb, na) in CERTS.items():
        crt, key = make_cert(san, nb, na)
        body = client.V1Secret(
            metadata=client.V1ObjectMeta(name=name, namespace=NAMESPACE,
                                         labels={"cluster-radar/scenario": "true"}),
            type="kubernetes.io/tls",
            data={"tls.crt": base64.b64encode(crt).decode(), "tls.key": base64.b64encode(key).decode()},
        )
        try:
            api.replace_namespaced_secret(name, NAMESPACE, body)
            action = "replaced"
        except client.ApiException as exc:
            if exc.status != 404:
                raise
            api.create_namespaced_secret(NAMESPACE, body)
            action = "created"
        print(f"{action} {NAMESPACE}/{name} SAN={san} notAfter={na:%Y-%m-%d}", flush=True)


if __name__ == "__main__":
    main()
