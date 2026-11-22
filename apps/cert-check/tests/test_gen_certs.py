"""gen-certs.sh output (openssl, RSA) through the real checks, mirroring the kind e2e setup:
t1–t5, t9 behind "the gateway", t6/t7 behind "the decoy", t8 not resolvable."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import FakeKube, cfg_for, ingress
from expected import DOMAIN, compare

from cert_check import runner
from cert_check.kube import SecretInfo

HERE = Path(__file__).parent

pytestmark = [
    pytest.mark.skipif(not (shutil.which("bash") and shutil.which("openssl")), reason="needs bash + openssl"),
    # On Windows `bash` resolves to WSL or Git Bash; Windows paths and MSYS path mangling of `-subj /CN=...`
    # break gen-certs.sh there. Run this test on Linux or inside WSL2.
    pytest.mark.skipif(sys.platform == "win32", reason="gen-certs.sh needs Linux/WSL2, not Windows bash"),
]


@pytest.fixture(scope="module")
def certdir(tmp_path_factory):
    d = tmp_path_factory.mktemp("certs")
    subprocess.run(["bash", str(HERE / "gen-certs.sh"), str(d)], check=True, capture_output=True)
    return d


def test_gen_certs_t1_t9(certdir, tls_server):

    read = lambda n: (certdir / n).read_bytes()  # noqa: E731
    # One local server playing the Gateway (SNI -> right cert) and one decoy.
    # Python's server cannot pick a cert per SNI easily, so run one server per host instead.
    hosts = {}
    for n in ["t1", "t2", "t3", "t4", "t5", "t9"]:
        status = 503 if n == "t9" else 200
        hosts[f"{n}.{DOMAIN}"] = tls_server(read(f"{n}.crt"), read(f"{n}.key"), status=status)
    decoy = tls_server(read("decoy.crt"), read("decoy.key"))
    hosts[f"t6.{DOMAIN}"] = decoy
    hosts[f"t7.{DOMAIN}"] = decoy

    secrets = {("cc-test", f"{n}-tls"): SecretInfo("kubernetes.io/tls", read(f"{n}.crt"))
               for n in ["t1", "t2", "t3", "t4", "t5", "t7", "t8", "t9"]}
    run = {"findings": []}
    for host, srv in hosts.items() | {("t8.invalid", None)}:
        n = host.split(".")[0]
        kube = FakeKube(ingresses=[ingress("cc-test", n, [{"hosts": [host], "secretName": f"{n}-tls"}])],
                        secrets=secrets)
        cfg = cfg_for(srv, resolve={host: "127.0.0.1"} if srv else {})
        run["findings"] += runner.run(cfg, kube).run["findings"]
    assert compare(run) == []
