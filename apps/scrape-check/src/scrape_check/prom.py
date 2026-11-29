"""Minimal read-only Prometheus HTTP API client (/api/v1/targets, /api/v1/query)."""

import httpx


class PromError(RuntimeError):
    pass


class Prometheus:
    def __init__(self, url: str, timeout_s: float = 10.0):
        self.url = url.rstrip("/")
        self._http = httpx.Client(timeout=timeout_s)

    def _get(self, path: str, params: dict) -> dict:
        try:
            r = self._http.get(f"{self.url}{path}", params=params)
        except httpx.HTTPError as e:
            raise PromError(f"GET {path}: {type(e).__name__}: {e}") from None
        try:
            body = r.json()
        except ValueError:
            raise PromError(f"GET {path}: HTTP {r.status_code}, not JSON") from None
        if r.status_code != 200 or body.get("status") != "success":
            raise PromError(f"GET {path}: HTTP {r.status_code} {body.get('errorType', '')} {body.get('error', '')}".strip())
        return body.get("data") or {}

    def targets(self) -> dict:
        """{"activeTargets": [...], "droppedTargets": [...]}"""
        return self._get("/api/v1/targets", {"state": "any"})

    def query(self, q: str) -> list[dict]:
        """Instant query, returns the result vector."""
        data = self._get("/api/v1/query", {"query": q})
        if data.get("resultType") != "vector":
            raise PromError(f"query returned {data.get('resultType')}, expected vector")
        return data.get("result") or []
