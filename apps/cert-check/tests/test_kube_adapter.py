"""Kube adapter against a stand-in `kubernetes` module (the real client is not needed for unit tests).
Checks call shapes, 404/403 handling and that nothing but tls.crt leaves get_secret."""

import base64
import sys
import types

import pytest

from cert_check import kube as kube_mod


class ApiException(Exception):
    def __init__(self, status, reason=""):
        super().__init__(reason)
        self.status, self.reason = status, reason


@pytest.fixture
def fake_k8s(monkeypatch):
    state = {"calls": [], "objects": {}, "errors": {}, "secret": None}

    class CustomObjectsApi:
        def __init__(self, api): pass

        def list_cluster_custom_object(self, group, version, plural):
            state["calls"].append(("cluster", group, version, plural))
            if plural in state["errors"]:
                raise state["errors"][plural]
            return {"items": state["objects"].get(plural, [])}

        def list_namespaced_custom_object(self, group, version, namespace, plural):
            state["calls"].append(("ns", group, version, namespace, plural))
            return {"items": state["objects"].get(plural, [])}

    class CoreV1Api:
        def __init__(self, api): pass

        def read_namespaced_secret(self, name, namespace):
            if isinstance(state["secret"], Exception):
                raise state["secret"]
            return state["secret"]

    class ConfigException(Exception):
        pass

    client = types.SimpleNamespace(CustomObjectsApi=CustomObjectsApi, CoreV1Api=CoreV1Api,
                                   ApiClient=lambda: object(), ApiException=ApiException)
    config = types.SimpleNamespace(ConfigException=ConfigException,
                                   load_incluster_config=lambda: (_ for _ in ()).throw(ConfigException()),
                                   load_kube_config=lambda: state.setdefault("kubeconfig", True))
    pkg = types.ModuleType("kubernetes")
    pkg.client, pkg.config = client, config
    monkeypatch.setitem(sys.modules, "kubernetes", pkg)
    return state


def test_lists_and_404(fake_k8s):
    fake_k8s["objects"] = {"ingresses": [{"metadata": {"name": "a"}}]}
    k = kube_mod.Kube()
    assert fake_k8s["kubeconfig"]  # fell back from in-cluster to kubeconfig
    assert k.list_ingresses(None) == [{"metadata": {"name": "a"}}]
    assert ("cluster", "networking.k8s.io", "v1", "ingresses") in fake_k8s["calls"]
    k.list_ingresses("web")
    assert ("ns", "networking.k8s.io", "v1", "web", "ingresses") in fake_k8s["calls"]
    fake_k8s["errors"]["gateways"] = ApiException(404, "Not Found")
    assert k.list_gateway_api("gateways", None) == []
    fake_k8s["errors"]["httproutes"] = ApiException(403, "Forbidden")
    with pytest.raises(kube_mod.KubeError, match="403"):
        k.list_gateway_api("httproutes", None)


def test_secret(fake_k8s):
    k = kube_mod.Kube()
    pem = b"-----BEGIN CERTIFICATE-----\nx\n-----END CERTIFICATE-----\n"
    fake_k8s["secret"] = types.SimpleNamespace(type="kubernetes.io/tls", data={
        "tls.crt": base64.b64encode(pem).decode(), "tls.key": base64.b64encode(b"SECRET").decode()})
    info = k.get_secret("web", "s")
    assert info == kube_mod.SecretInfo("kubernetes.io/tls", pem)
    assert b"SECRET" not in repr(info).encode()
    fake_k8s["secret"] = types.SimpleNamespace(type="Opaque", data=None)
    assert k.get_secret("web", "s") == kube_mod.SecretInfo("Opaque", None)
    fake_k8s["secret"] = ApiException(404)
    assert k.get_secret("web", "s") is None
    fake_k8s["secret"] = ApiException(403, "Forbidden")
    with pytest.raises(kube_mod.KubeError):
        k.get_secret("web", "s")
