"""Thin read-only Kubernetes adapter. Returns raw API dicts.

Security (spec 20): from a Secret only `type` and `data["tls.crt"]` leave this module.
`tls.key` is never read; the parsed Secret object is dropped immediately.
"""

import base64
import binascii
from dataclasses import dataclass

GW_GROUP = "gateway.networking.k8s.io"
GW_VERSION = "v1"


class KubeError(RuntimeError):
    pass


@dataclass(frozen=True)
class SecretInfo:
    type: str
    tls_crt: bytes | None  # decoded PEM, None if the key is missing or not base64


def secret_info_from_obj(obj: dict) -> SecretInfo:
    raw = (obj.get("data") or {}).get("tls.crt")
    crt = None
    if raw:
        try:
            crt = base64.b64decode(raw, validate=True)
        except (binascii.Error, ValueError):
            crt = None
    return SecretInfo(type=obj.get("type") or "", tls_crt=crt)


class Kube:
    """Uses the official `kubernetes` client. In a pod: in-cluster config, otherwise ~/.kube/config."""

    def __init__(self):
        from kubernetes import client, config

        try:
            config.load_incluster_config()
        except config.ConfigException:
            config.load_kube_config()
        self._client = client
        self._api = client.ApiClient()

    def _err(self, e, what: str) -> KubeError:
        status = getattr(e, "status", None)
        return KubeError(f"{what}: HTTP {status} {getattr(e, 'reason', '') or e}".strip())

    # Ingress and Gateway API objects are read through CustomObjectsApi: it returns plain JSON dicts
    # in every client version (no model conversion) and raises ApiException on non-2xx.

    def _list(self, group: str, version: str, plural: str, namespace: str | None) -> list[dict]:
        api = self._client.CustomObjectsApi(self._api)
        if namespace:
            r = api.list_namespaced_custom_object(group, version, namespace, plural)
        else:
            r = api.list_cluster_custom_object(group, version, plural)
        return (r or {}).get("items") or []

    def list_ingresses(self, namespace: str | None) -> list[dict]:
        try:
            return self._list("networking.k8s.io", "v1", "ingresses", namespace)
        except self._client.ApiException as e:
            raise self._err(e, "list ingresses") from None

    def list_gateway_api(self, plural: str, namespace: str | None) -> list[dict]:
        """`gateways` or `httproutes`. Missing CRDs (404) = no objects."""
        try:
            return self._list(GW_GROUP, GW_VERSION, plural, namespace)
        except self._client.ApiException as e:
            if e.status == 404:
                return []
            raise self._err(e, f"list {plural}") from None

    def get_secret(self, namespace: str, name: str) -> SecretInfo | None:
        """None if the Secret does not exist. Only `.type` and `.data["tls.crt"]` are touched."""
        api = self._client.CoreV1Api(self._api)
        try:
            sec = api.read_namespaced_secret(name, namespace)
        except self._client.ApiException as e:
            if e.status == 404:
                return None
            raise self._err(e, f"get secret {namespace}/{name}") from None
        try:
            return secret_info_from_obj({"type": sec.type, "data": {"tls.crt": (sec.data or {}).get("tls.crt")}})
        finally:
            del sec
