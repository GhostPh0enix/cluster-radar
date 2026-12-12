"""„Interní CA“ Pražírny pro demo prostředí (spec 32). Vzor scenarios/C-cert-check/gen_certs.py.

Běží jako Job v image cert-check (má cryptography a kubernetes) při každém syncu ArgoCD. Vytvoří CA
„Prazirna Internal CA“ a jí podepsané certifikáty, které Let's Encrypt vystavit neumí (vypršelý, brzy vypršující).
Platnost se počítá od teď, proto nic z toho není v Gitu: žádné klíče a „vyprší za 10 dní“ platí pořád.
Klíč CA se nikam neukládá (CA se při každém běhu vytvoří znovu), tls.crt = certifikát + CA.
"""

from __future__ import annotations

import base64
import os
from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from kubernetes import client, config

NAMESPACE = os.environ.get("NAMESPACE", "shop")
DOMAIN = os.environ.get("DOMAIN", "gphoenix.eu")
NOW = datetime.now(timezone.utc)
DAY = timedelta(days=1)
ORG = "Prazirna s.r.o."

# Secret -> (host, platnost od, platnost do)
CERTS = {
    "status-tls": (f"status.{DOMAIN}", NOW - 355 * DAY, NOW + 10 * DAY),           # C01 vyprší za 10 dní
    "legacy-tls": (f"legacy.{DOMAIN}", NOW - 367 * DAY, NOW - 2 * DAY),            # C02 vypršel před 2 dny
    "internal-metrics-tls": (f"metrics.internal.{DOMAIN}", NOW - 30 * DAY, NOW + 335 * DAY),  # C07 host bez DNS
    # C06 Secret admin-tls schválně neexistuje.
}


def _name(cn: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, ORG)])


def make_ca() -> tuple[ec.EllipticCurvePrivateKey, x509.Certificate]:
    key = ec.generate_private_key(ec.SECP256R1())
    name = _name("Prazirna Internal CA")
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(NOW - 3 * 365 * DAY)
        .not_valid_after(NOW + 7 * 365 * DAY)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False, key_encipherment=False,
                                     data_encipherment=False, key_agreement=False, key_cert_sign=True,
                                     crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
        .sign(key, hashes.SHA256())
    )
    return key, cert


def make_cert(ca_key, ca_cert: x509.Certificate, host: str, not_before: datetime,
              not_after: datetime) -> tuple[bytes, bytes]:
    key = ec.generate_private_key(ec.SECP256R1())
    cert = (
        x509.CertificateBuilder()
        .subject_name(_name(host))
        .issuer_name(ca_cert.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(not_before)
        .not_valid_after(not_after)
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    crt = cert.public_bytes(serialization.Encoding.PEM) + ca_cert.public_bytes(serialization.Encoding.PEM)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption())
    return crt, pem


def main() -> None:
    config.load_incluster_config()
    api = client.CoreV1Api()
    ca_key, ca_cert = make_ca()
    for name, (host, nb, na) in CERTS.items():
        crt, key = make_cert(ca_key, ca_cert, host, nb, na)
        body = client.V1Secret(
            metadata=client.V1ObjectMeta(name=name, namespace=NAMESPACE,
                                         labels={"cluster-radar/demo": "true",
                                                 "app.kubernetes.io/part-of": "prazirna",
                                                 "app.kubernetes.io/managed-by": "internal-ca-certs"}),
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
        print(f"{action} {NAMESPACE}/{name} SAN={host} notAfter={na:%Y-%m-%d}", flush=True)


if __name__ == "__main__":
    main()
