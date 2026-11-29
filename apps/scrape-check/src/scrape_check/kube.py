"""Thin read-only Kubernetes adapter. Returns plain API dicts (camelCase keys, as in `kubectl get -o json`).

RBAC (spec 30): get/list on services, endpointslices, pods, namespaces, servicemonitors, podmonitors,
prometheuses. Never secrets.
"""

MON_GROUP = "monitoring.coreos.com"
MON_VERSION = "v1"


class KubeError(RuntimeError):
    pass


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
        return KubeError(f"{what}: HTTP {getattr(e, 'status', None)} {getattr(e, 'reason', '') or e}".strip())

    def _dict(self, obj) -> dict:
        return self._api.sanitize_for_serialization(obj)

    def get_service(self, namespace: str, name: str) -> dict | None:
        try:
            return self._dict(self._client.CoreV1Api(self._api).read_namespaced_service(name, namespace))
        except self._client.ApiException as e:
            if e.status == 404:
                return None
            raise self._err(e, f"get service {namespace}/{name}") from None

    def list_endpointslices(self, namespace: str, service: str) -> list[dict]:
        try:
            r = self._client.DiscoveryV1Api(self._api).list_namespaced_endpoint_slice(
                namespace, label_selector=f"kubernetes.io/service-name={service}")
        except self._client.ApiException as e:
            raise self._err(e, f"list endpointslices {namespace}") from None
        return self._dict(r).get("items") or []

    def list_pods(self, namespace: str) -> list[dict]:
        try:
            r = self._client.CoreV1Api(self._api).list_namespaced_pod(namespace)
        except self._client.ApiException as e:
            raise self._err(e, f"list pods {namespace}") from None
        return self._dict(r).get("items") or []

    def get_namespace(self, name: str) -> dict | None:
        try:
            return self._dict(self._client.CoreV1Api(self._api).read_namespace(name))
        except self._client.ApiException as e:
            if e.status == 404:
                return None
            raise self._err(e, f"get namespace {name}") from None

    def _list_monitors(self, plural: str) -> list[dict]:
        """Cluster-wide: a monitor in another namespace can cover this one via namespaceSelector.
        Missing CRD (404) = no monitors."""
        api = self._client.CustomObjectsApi(self._api)
        try:
            r = api.list_cluster_custom_object(MON_GROUP, MON_VERSION, plural)
        except self._client.ApiException as e:
            if e.status == 404:
                return []
            raise self._err(e, f"list {plural}") from None
        return (r or {}).get("items") or []

    def list_servicemonitors(self) -> list[dict]:
        return self._list_monitors("servicemonitors")

    def list_podmonitors(self) -> list[dict]:
        return self._list_monitors("podmonitors")

    def get_prometheus(self, namespace: str, name: str) -> dict | None:
        api = self._client.CustomObjectsApi(self._api)
        try:
            return api.get_namespaced_custom_object(MON_GROUP, MON_VERSION, namespace, "prometheuses", name)
        except self._client.ApiException as e:
            if e.status == 404:
                return None
            raise self._err(e, f"get prometheus {namespace}/{name}") from None
