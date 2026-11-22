#!/usr/bin/env bash
# Spec 20, T1–T9 on kind. Run from anywhere:   bash apps/cert-check/tests/e2e/run.sh
#
# Needs: a running kind cluster from hack/kind/up.sh (Gateway API + a Gateway implementation that
# gives the Gateway an address), docker, kind, kubectl, python3, openssl.
#
# Env: KIND_CLUSTER (cluster-radar), GATEWAY_CLASS (auto), GATEWAY_IP (auto from Gateway status),
#      KEEP=1 keeps namespace cc-test for debugging, SKIP_BUILD=1 reuses the cert-check:e2e image.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
APP=$(cd "$HERE/../.." && pwd)
NS=cc-test
D=cert-check.test
KIND_CLUSTER=${KIND_CLUSTER:-cluster-radar}
IMAGE=cert-check:e2e
WORK=$(mktemp -d)

log() { printf '\n=== %s\n' "$*" >&2; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

cleanup() {
  rm -rf "$WORK"
  if [[ "${KEEP:-0}" != 1 ]]; then
    kubectl delete ns "$NS" --ignore-not-found --wait=false >/dev/null 2>&1 || true
    kubectl delete clusterrolebinding,clusterrole cc-test-cert-check --ignore-not-found >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

for b in docker kind kubectl python3 openssl; do command -v "$b" >/dev/null || die "missing: $b"; done
kubectl get crd gateways.gateway.networking.k8s.io >/dev/null 2>&1 || die "Gateway API CRDs not installed (spec 11)"
GATEWAY_CLASS=${GATEWAY_CLASS:-$(kubectl get gatewayclass -o jsonpath='{.items[0].metadata.name}')}
[[ -n "$GATEWAY_CLASS" ]] || die "no GatewayClass in the cluster"

log "certificates"
bash "$APP/tests/gen-certs.sh" "$WORK/certs"

if [[ "${SKIP_BUILD:-0}" != 1 ]]; then
  log "image $IMAGE"
  [[ -f "$APP/uv.lock" ]] || die "apps/cert-check/uv.lock missing – run 'uv lock' in apps/cert-check first"
  docker build -t "$IMAGE" "$APP"
  kind load docker-image "$IMAGE" --name "$KIND_CLUSTER"
fi

log "namespace $NS, secrets"
kubectl delete ns "$NS" --ignore-not-found --wait=true >/dev/null
kubectl create ns "$NS" >/dev/null
for n in t1 t2 t3 t4 t5 t7 t8 t9 decoy; do
  kubectl -n "$NS" create secret tls "$n-tls" --cert "$WORK/certs/$n.crt" --key "$WORK/certs/$n.key" >/dev/null
done

log "backend, decoy, gateway (class $GATEWAY_CLASS), routes, ingresses"
listener() {
  cat <<EOF
    - name: $1
      protocol: HTTPS
      port: 443
      hostname: $1.$D
      tls:
        mode: Terminate
        certificateRefs: [{kind: Secret, name: $1-tls}]
EOF
}
{
cat <<EOF
apiVersion: apps/v1
kind: Deployment
metadata: {name: backend, namespace: $NS}
spec:
  replicas: 1
  selector: {matchLabels: {app: backend}}
  template:
    metadata: {labels: {app: backend}}
    spec:
      containers:
        - name: podinfo
          image: ghcr.io/stefanprodan/podinfo:6.17.0
          args: [./podinfo, --port=9898]
          ports: [{name: http, containerPort: 9898}]
          readinessProbe: {httpGet: {path: /readyz, port: http}}
---
apiVersion: v1
kind: Service
metadata: {name: backend, namespace: $NS}
spec:
  selector: {app: backend}
  ports: [{name: http, port: 9898, targetPort: http}]
---
# T9: no pod matches -> no endpoints -> the gateway answers 503
apiVersion: v1
kind: Service
metadata: {name: no-endpoints, namespace: $NS}
spec:
  selector: {app: does-not-exist}
  ports: [{name: http, port: 9898, targetPort: 9898}]
---
# T6/T7: a plain TLS server with the "decoy" certificate for any SNI
apiVersion: v1
kind: ConfigMap
metadata: {name: decoy, namespace: $NS}
data:
  default.conf: |
    server {
      listen 8443 ssl default_server;
      ssl_certificate     /tls/tls.crt;
      ssl_certificate_key /tls/tls.key;
      location / { return 200 "decoy\n"; }
    }
---
apiVersion: apps/v1
kind: Deployment
metadata: {name: decoy, namespace: $NS}
spec:
  replicas: 1
  selector: {matchLabels: {app: decoy}}
  template:
    metadata: {labels: {app: decoy}}
    spec:
      containers:
        - name: nginx
          image: nginxinc/nginx-unprivileged:1.27-alpine
          ports: [{name: https, containerPort: 8443}]
          readinessProbe: {tcpSocket: {port: https}}
          volumeMounts:
            - {name: conf, mountPath: /etc/nginx/conf.d}
            - {name: tls, mountPath: /tls}
      volumes:
        - {name: conf, configMap: {name: decoy}}
        - {name: tls, secret: {secretName: decoy-tls}}
---
apiVersion: v1
kind: Service
metadata: {name: decoy, namespace: $NS}
spec:
  selector: {app: decoy}
  ports: [{name: https, port: 443, targetPort: https}]
---
apiVersion: gateway.networking.k8s.io/v1
kind: Gateway
metadata: {name: cc-test, namespace: $NS}
spec:
  gatewayClassName: $GATEWAY_CLASS
  listeners:
EOF
for n in t1 t2 t3 t4 t5 t9; do listener "$n"; done
cat <<EOF
---
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata: {name: backend, namespace: $NS}
spec:
  parentRefs: [{name: cc-test}]
  hostnames: [t1.$D, t2.$D, t3.$D, t4.$D, t5.$D]
  rules: [{backendRefs: [{name: backend, port: 9898}]}]
---
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata: {name: no-endpoints, namespace: $NS}
spec:
  parentRefs: [{name: cc-test}]
  hostnames: [t9.$D]
  rules: [{backendRefs: [{name: no-endpoints, port: 9898}]}]
---
# T6–T8 come from Ingress objects. cert-check only reads them, no Ingress controller is needed.
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata: {name: t6, namespace: $NS}
spec:
  ingressClassName: cert-check-e2e-none
  tls: [{hosts: [t6.$D], secretName: t6-tls}]   # this Secret does not exist (T6)
  defaultBackend: {service: {name: backend, port: {number: 9898}}}
---
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata: {name: t7, namespace: $NS}
spec:
  ingressClassName: cert-check-e2e-none
  tls: [{hosts: [t7.$D], secretName: t7-tls}]
  defaultBackend: {service: {name: backend, port: {number: 9898}}}
---
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata: {name: t8, namespace: $NS}
spec:
  ingressClassName: cert-check-e2e-none
  tls: [{hosts: [t8.invalid], secretName: t8-tls}]
  defaultBackend: {service: {name: backend, port: {number: 9898}}}
---
apiVersion: v1
kind: ServiceAccount
metadata: {name: cert-check, namespace: $NS}
---
# RBAC from the README (secrets: only get is used)
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRole
metadata: {name: cc-test-cert-check}
rules:
  - {apiGroups: [networking.k8s.io], resources: [ingresses], verbs: [get, list]}
  - {apiGroups: [gateway.networking.k8s.io], resources: [gateways, httproutes], verbs: [get, list]}
  - {apiGroups: [""], resources: [secrets], verbs: [get]}
---
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRoleBinding
metadata: {name: cc-test-cert-check}
roleRef: {apiGroup: rbac.authorization.k8s.io, kind: ClusterRole, name: cc-test-cert-check}
subjects: [{kind: ServiceAccount, name: cert-check, namespace: $NS}]
EOF
} > "$WORK/setup.yaml"
kubectl apply -f "$WORK/setup.yaml" >/dev/null

log "waiting for pods and the Gateway"
kubectl -n "$NS" rollout status deploy/backend --timeout=180s
kubectl -n "$NS" rollout status deploy/decoy --timeout=180s
kubectl -n "$NS" wait gateway/cc-test --for=condition=Programmed --timeout=180s \
  || die "Gateway not Programmed: kubectl -n $NS describe gateway cc-test"

GATEWAY_IP=${GATEWAY_IP:-$(kubectl -n "$NS" get gateway cc-test -o jsonpath='{.status.addresses[0].value}')}
[[ -n "$GATEWAY_IP" ]] || die "Gateway has no address – kind needs LoadBalancer IPs (Cilium LB IPAM / cloud-provider-kind). Or set GATEWAY_IP."
DECOY_IP=$(kubectl -n "$NS" get svc decoy -o jsonpath='{.spec.clusterIP}')
RESOLVE="t1.$D=$GATEWAY_IP,t2.$D=$GATEWAY_IP,t3.$D=$GATEWAY_IP,t4.$D=$GATEWAY_IP,t5.$D=$GATEWAY_IP,t9.$D=$GATEWAY_IP,t6.$D=$DECOY_IP,t7.$D=$DECOY_IP"
echo "gateway=$GATEWAY_IP decoy=$DECOY_IP" >&2

log "cert-check Job"
cat <<EOF | kubectl apply -f - >/dev/null
apiVersion: batch/v1
kind: Job
metadata: {name: cert-check, namespace: $NS}
spec:
  backoffLimit: 0
  template:
    spec:
      serviceAccountName: cert-check
      restartPolicy: Never
      securityContext: {runAsNonRoot: true}
      containers:
        - name: cert-check
          image: $IMAGE
          imagePullPolicy: Never
          args: [cert-check, run, --namespace, $NS, --compact]
          env: [{name: CERT_CHECK_RESOLVE, value: "$RESOLVE"}]
EOF
for _ in $(seq 1 90); do
  st=$(kubectl -n "$NS" get job cert-check -o jsonpath='{.status.succeeded}{.status.failed}')
  [[ -n "$st" ]] && break
  sleep 2
done
kubectl -n "$NS" logs job/cert-check -c cert-check > "$WORK/out.txt" || true
[[ "$(kubectl -n "$NS" get job cert-check -o jsonpath='{.status.succeeded}')" == 1 ]] \
  || { cat "$WORK/out.txt" >&2; die "cert-check Job failed"; }

log "result"
python3 "$HERE/check_e2e.py" "$WORK/out.txt"
