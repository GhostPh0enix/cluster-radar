"""MCP tools for the agent `radar` (spec 21, spec 42). Same functions as the HTTP API, no secret data.

Mounted by api.create_app on /mcp (streamable HTTP), so the tools share the process, port 8080,
the run lock and the metrics snapshot with the API and the scheduler.
"""

import asyncio
import logging

from fastmcp import FastMCP

from . import validate
from .checks import MAX_RESULT

log = logging.getLogger("cert_check")


def trim_evidence(run: dict) -> dict:
    """Spec 21: no `findings[].evidence` longer than 2000 chars (the checks already cut them, this guards
    the MCP output if that ever changes)."""
    for f in run.get("findings") or []:
        for e in f.get("evidence") or []:
            for k in ("query", "result"):
                v = e.get(k)
                if isinstance(v, str) and len(v) > MAX_RESULT:
                    e[k] = v[: MAX_RESULT - 1] + "…"
    return run


def create_mcp(svc) -> FastMCP:
    """`svc` = api.Service."""
    mcp = FastMCP("cert-check")

    async def call(what: str, fn, *args) -> dict:
        try:
            return await asyncio.to_thread(fn, *args)
        except Exception as e:  # discovery failed (RBAC, API down): tell the agent, do not crash the session
            log.exception(f"mcp {what} failed")
            return {"error": f"{type(e).__name__}: {e}"}

    @mcp.tool
    async def cert_list_targets() -> dict:
        """Lists TLS hosts the cluster serves: hosts from Ingress (spec.tls) and Gateway HTTPS listeners
        (incl. HTTPRoute hostnames). Returns {"targets": [{"kind", "namespace", "name", "host"}]}.
        Read-only, returns no secret data."""
        return await call("cert_list_targets", lambda: {"targets": svc.targets()})

    @mcp.tool
    async def cert_check_host(host: str, port: int = 443) -> dict:
        """Checks the TLS certificate of one domain (deterministic checks, read-only).

        Host served by the cluster: all checks CC1–CC6 (secret_present, secret_validity, dns_resolve,
        tls_match = server returns the certificate from the Secret, http_reachable, alert_present).
        Host outside the cluster: only dns_resolve, tls_match (server returns a valid certificate for the host),
        secret_validity (days left of the server certificate), http_reachable; secret_present and
        alert_present are skip. Returns the run JSON (findings[], targets[], summary) and `certificate` with
        public fields only (subject, issuer, san, not_before, not_after, days_left, serial, sha256,
        self_signed, source). Never PEM, keys or Secret data. Returns {"error": ...} for invalid input.
        """
        try:
            h, p = validate.host(host), validate.port(port)
        except ValueError as e:
            return {"error": str(e)}
        return await call("cert_check_host", svc.check_host, h, p)

    @mcp.tool
    async def cert_check_cluster(namespace: str | None = None) -> dict:
        """Runs the certificate check for all TLS hosts in the cluster (or one namespace): checks CC1–CC6 per
        host. Returns the run JSON: summary, targets[] (status and message per host) and findings[] with
        status pass/warn/fail/error/skip, message and evidence. Read-only, returns no secret data.
        May take up to a minute in a large cluster."""
        try:
            ns = validate.namespace(namespace)
        except ValueError as e:
            return {"error": str(e)}
        return await call("cert_check_cluster", lambda: trim_evidence(svc.run(ns).run))

    return mcp
