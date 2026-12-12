"""SQLite úložiště běhů cert-check, vyšetřování agenta a nastavení (spec 50)."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    module TEXT NOT NULL,
    status TEXT NOT NULL,            -- running | done | error
    trigger TEXT NOT NULL,           -- manual | schedule
    started_at TEXT NOT NULL,
    finished_at TEXT,
    summary TEXT,                    -- JSON {pass, warn, fail, error, skip}
    result TEXT,                     -- JSON běhu podle spec 01
    error TEXT
);
CREATE TABLE IF NOT EXISTS investigations (
    id TEXT PRIMARY KEY,
    question TEXT NOT NULL,
    status TEXT NOT NULL,            -- running | done | error
    created_at TEXT NOT NULL,
    finished_at TEXT,
    model TEXT,
    answer TEXT,                     -- celý text odpovědi agenta
    diagnosis TEXT,                  -- JSON diagnózy podle spec 01
    tool_calls INTEGER,
    duration_s REAL,
    error TEXT
);
CREATE TABLE IF NOT EXISTS measurements (
    id TEXT PRIMARY KEY,
    scenario_set TEXT NOT NULL,      -- dev | test | all | custom
    scenarios TEXT NOT NULL,         -- JSON seznam ID
    runs INTEGER NOT NULL,
    model TEXT,
    status TEXT NOT NULL,            -- running | cancelling | done | cancelled | error
    created_at TEXT NOT NULL,
    finished_at TEXT,
    total INTEGER NOT NULL,
    done INTEGER NOT NULL DEFAULT 0,
    error TEXT
);
CREATE TABLE IF NOT EXISTS measurement_rows (
    measurement_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    scenario TEXT NOT NULL,
    run INTEGER NOT NULL,
    expected TEXT NOT NULL,
    root_cause TEXT,
    correct INTEGER,
    confidence TEXT,
    duration_s REAL,
    tool_calls INTEGER,
    input_tokens INTEGER,
    output_tokens INTEGER,
    cost_usd REAL,
    investigation_id TEXT,
    error TEXT,
    PRIMARY KEY (measurement_id, seq)
);
CREATE TABLE IF NOT EXISTS watched_hosts (
    host TEXT PRIMARY KEY,
    port INTEGER NOT NULL DEFAULT 443,
    source TEXT NOT NULL,            -- manual | discovered
    added_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chaos_scenarios (
    id TEXT PRIMARY KEY,             -- U-<8 znaků> (spec 61)
    scenario_json TEXT NOT NULL,     -- scénář schéma v2 (normalizovaný z validate)
    source TEXT NOT NULL,            -- user | agent
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

JSON_COLUMNS = {"summary", "result", "diagnosis", "scenarios", "steps", "context_json", "scenario_json"}

# Sloupce přidané po první verzi (DB na PVC už existuje): doplní se přes ALTER TABLE.
MIGRATIONS = {
    "investigations": {
        "input_tokens": "INTEGER",
        "output_tokens": "INTEGER",
        "measurement_id": "TEXT",
        # chat (spec 51)
        "page": "TEXT",              # certifikaty | metriky | porucha | agent
        "thread_id": "TEXT",
        "context_json": "TEXT",      # kontext stránky, který šel agentovi
        "agent": "TEXT",             # radar | scrape-investigator (NULL = scrape-investigator, starší záznamy)
        "a2a_context_id": "TEXT",    # contextId z odpovědi A2A, navazující dotaz ho posílá
        "steps": "TEXT",             # průběžné kroky během běhu (JSON)
    },
    "runs": {"external_id": "TEXT", "scenario_id": "TEXT"},  # scenario_id: test řízené poruchy (spec 61)
}


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Database:
    """Tenká vrstva nad sqlite3. Jedno spojení, zámek kvůli vláknům FastAPI."""

    def __init__(self, path: Path):
        if str(path) != ":memory:":
            path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._conn.executescript(SCHEMA)
            for table, columns in MIGRATIONS.items():
                existing = {r[1] for r in self._conn.execute(f"PRAGMA table_info({table})")}
                for name, kind in columns.items():
                    if name not in existing:
                        self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
            # Index až po migraci (sloupec ve staré DB vzniká přes ALTER TABLE).
            self._conn.execute("CREATE INDEX IF NOT EXISTS investigations_thread ON investigations (thread_id)")
            self._conn.commit()

    # ------------------------------------------------------------------ pomocné

    @staticmethod
    def _row(row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        out = dict(row)
        for key in JSON_COLUMNS & out.keys():
            if out[key] is not None:
                out[key] = json.loads(out[key])
        return out

    def _exec(self, sql: str, params: tuple = ()) -> None:
        with self._lock:
            self._conn.execute(sql, params)
            self._conn.commit()

    def _all(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [self._row(r) for r in rows]  # type: ignore[misc]

    def _one(self, sql: str, params: tuple = ()) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(sql, params).fetchone()
        return self._row(row)

    # ------------------------------------------------------------------ běhy

    def create_run(self, run_id: str, module: str, trigger: str = "manual", external_id: str | None = None,
                   scenario_id: str | None = None) -> None:
        self._exec(
            "INSERT INTO runs (id, module, status, trigger, started_at, external_id, scenario_id) "
            "VALUES (?, ?, 'running', ?, ?, ?, ?)",
            (run_id, module, trigger, now_iso(), external_id, scenario_id),
        )

    def finish_run(self, run_id: str, result: dict | None, error: str | None = None) -> None:
        summary = (result or {}).get("summary")
        self._exec(
            "UPDATE runs SET status = ?, finished_at = ?, summary = ?, result = ?, error = ? WHERE id = ?",
            (
                "error" if error else "done",
                now_iso(),
                json.dumps(summary) if summary is not None else None,
                json.dumps(result, ensure_ascii=False) if result is not None else None,
                error,
                run_id,
            ),
        )

    def list_runs(self, module: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        cols = "id, module, status, trigger, started_at, finished_at, summary, error, scenario_id"
        if module:
            return self._all(
                f"SELECT {cols} FROM runs WHERE module = ? ORDER BY started_at DESC LIMIT ?", (module, limit)
            )
        return self._all(f"SELECT {cols} FROM runs ORDER BY started_at DESC LIMIT ?", (limit,))

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        return self._one("SELECT * FROM runs WHERE id = ?", (run_id,))

    def last_runs_by_scenario(self, module: str = "chaos-check", limit: int = 300) -> dict[str, dict[str, Any]]:
        """Poslední běh každého scénáře (starší běhy bez scenario_id podle result.scenario.id)."""
        out: dict[str, dict[str, Any]] = {}
        for r in self._all("SELECT * FROM runs WHERE module = ? ORDER BY started_at DESC, rowid DESC LIMIT ?",
                           (module, limit)):
            sid = r.get("scenario_id") or ((r.get("result") or {}).get("scenario") or {}).get("id")
            if sid and sid not in out:
                out[sid] = r
        return out

    # ------------------------------------------------------------------ uložené testy řízené poruchy (spec 61)

    def list_chaos_scenarios(self) -> list[dict[str, Any]]:
        return self._all("SELECT * FROM chaos_scenarios ORDER BY created_at, rowid")

    def get_chaos_scenario(self, scenario_id: str) -> dict[str, Any] | None:
        return self._one("SELECT * FROM chaos_scenarios WHERE id = ?", (scenario_id,))

    def add_chaos_scenario(self, scenario_id: str, scenario: dict[str, Any], source: str) -> dict[str, Any]:
        self._exec(
            "INSERT INTO chaos_scenarios (id, scenario_json, source, created_at) VALUES (?, ?, ?, ?)",
            (scenario_id, json.dumps(scenario, ensure_ascii=False), source, now_iso()),
        )
        return self.get_chaos_scenario(scenario_id)  # type: ignore[return-value]

    def remove_chaos_scenario(self, scenario_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM chaos_scenarios WHERE id = ?", (scenario_id,))
            self._conn.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------------ vyšetřování

    def create_investigation(
        self,
        inv_id: str,
        question: str,
        model: str | None,
        measurement_id: str | None = None,
        *,
        agent: str | None = "scrape-investigator",
        page: str | None = None,
        thread_id: str | None = None,
        context: dict | None = None,
    ) -> None:
        self._exec(
            "INSERT INTO investigations (id, question, status, created_at, model, measurement_id, "
            "agent, page, thread_id, context_json) VALUES (?, ?, 'running', ?, ?, ?, ?, ?, ?, ?)",
            (
                inv_id, question, now_iso(), model, measurement_id, agent, page, thread_id,
                json.dumps(context, ensure_ascii=False) if context is not None else None,
            ),
        )

    def set_investigation_steps(self, inv_id: str, steps: list[dict[str, Any]]) -> None:
        self._exec("UPDATE investigations SET steps = ? WHERE id = ?", (json.dumps(steps, ensure_ascii=False), inv_id))

    def finish_investigation(
        self,
        inv_id: str,
        *,
        answer: str | None = None,
        diagnosis: dict | None = None,
        tool_calls: int | None = None,
        duration_s: float | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        a2a_context_id: str | None = None,
        error: str | None = None,
    ) -> None:
        self._exec(
            "UPDATE investigations SET status = ?, finished_at = ?, answer = ?, diagnosis = ?, "
            "tool_calls = ?, duration_s = ?, input_tokens = ?, output_tokens = ?, "
            "a2a_context_id = COALESCE(?, a2a_context_id), error = ? WHERE id = ?",
            (
                "error" if error else "done",
                now_iso(),
                answer,
                json.dumps(diagnosis, ensure_ascii=False) if diagnosis is not None else None,
                tool_calls,
                duration_s,
                input_tokens,
                output_tokens,
                a2a_context_id,
                error,
                inv_id,
            ),
        )

    def list_investigations(self, limit: int = 50, include_measurements: bool = False) -> list[dict[str, Any]]:
        where = "" if include_measurements else "WHERE measurement_id IS NULL "
        return self._all(
            "SELECT id, question, status, created_at, finished_at, model, diagnosis, tool_calls, duration_s, error, "
            f"page, thread_id, agent FROM investigations {where}ORDER BY created_at DESC LIMIT ?",
            (limit,),
        )

    # ------------------------------------------------------------------ chat (vlákna nad investigations)

    def thread_messages(self, thread_id: str) -> list[dict[str, Any]]:
        """Zprávy vlákna. Starší vyšetřování bez thread_id tvoří vlákno samo (thread_id = jeho id)."""
        return self._all(
            "SELECT * FROM investigations WHERE measurement_id IS NULL AND (thread_id = ? OR (thread_id IS NULL AND id = ?)) "
            "ORDER BY created_at, rowid",
            (thread_id, thread_id),
        )

    def list_threads(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._all(
            "SELECT id, question, status, created_at, diagnosis, error, page, thread_id, agent "
            "FROM investigations WHERE measurement_id IS NULL ORDER BY created_at, rowid"
        )
        threads: dict[str, dict[str, Any]] = {}
        for seq, r in enumerate(rows):
            tid = r["thread_id"] or r["id"]
            t = threads.get(tid)
            if t is None:
                t = threads[tid] = {
                    "thread_id": tid, "title": r["question"], "page": r["page"],
                    "agent": r["agent"] or "scrape-investigator", "created_at": r["created_at"], "messages": 0,
                }
            diagnosis = r["diagnosis"] or {}
            t.update(
                updated_at=r["created_at"], status=r["status"], messages=t["messages"] + 1,
                root_cause=diagnosis.get("root_cause"), confidence=diagnosis.get("confidence"),
                topic=diagnosis.get("topic"), last_id=r["id"], _seq=seq,
            )
        out = sorted(threads.values(), key=lambda t: (t["updated_at"], t["_seq"]), reverse=True)[:limit]
        for t in out:
            del t["_seq"]
        return out

    # ------------------------------------------------------------------ sledované domény (spec 51)

    def list_watched(self) -> list[dict[str, Any]]:
        return self._all("SELECT host, port, source, added_at FROM watched_hosts ORDER BY host")

    def add_watched(self, hosts: list[tuple[str, int]], source: str) -> int:
        with self._lock:
            before = self._conn.total_changes
            self._conn.executemany(
                "INSERT OR IGNORE INTO watched_hosts (host, port, source, added_at) VALUES (?, ?, ?, ?)",
                [(h, p, source, now_iso()) for h, p in hosts],
            )
            self._conn.commit()
            return self._conn.total_changes - before

    def remove_watched(self, host: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM watched_hosts WHERE host = ?", (host,))
            self._conn.commit()
            return cur.rowcount > 0

    def last_run_at(self, module: str, trigger: str) -> str | None:
        row = self._one(
            "SELECT started_at FROM runs WHERE module = ? AND trigger = ? ORDER BY started_at DESC LIMIT 1",
            (module, trigger),
        )
        return row["started_at"] if row else None

    # ------------------------------------------------------------------ měření agenta

    def create_measurement(
        self, m_id: str, scenario_set: str, scenarios: list[str], runs: int, model: str | None
    ) -> None:
        self._exec(
            "INSERT INTO measurements (id, scenario_set, scenarios, runs, model, status, created_at, total) "
            "VALUES (?, ?, ?, ?, ?, 'running', ?, ?)",
            (m_id, scenario_set, json.dumps(scenarios), runs, model, now_iso(), len(scenarios) * runs),
        )

    def add_measurement_row(self, m_id: str, seq: int, row: dict[str, Any]) -> None:
        cols = ["measurement_id", "seq", *row.keys()]
        marks = ", ".join("?" for _ in cols)
        with self._lock:
            self._conn.execute(
                f"INSERT INTO measurement_rows ({', '.join(cols)}) VALUES ({marks})", (m_id, seq, *row.values())
            )
            self._conn.execute("UPDATE measurements SET done = done + 1 WHERE id = ?", (m_id,))
            self._conn.commit()

    def set_measurement_status(self, m_id: str, status: str, error: str | None = None) -> None:
        finished = now_iso() if status in ("done", "cancelled", "error") else None
        self._exec(
            "UPDATE measurements SET status = ?, error = COALESCE(?, error), "
            "finished_at = COALESCE(?, finished_at) WHERE id = ?",
            (status, error, finished, m_id),
        )

    def get_measurement(self, m_id: str) -> dict[str, Any] | None:
        m = self._one("SELECT * FROM measurements WHERE id = ?", (m_id,))
        if m:
            m["rows"] = self._all("SELECT * FROM measurement_rows WHERE measurement_id = ? ORDER BY seq", (m_id,))
        return m

    def list_measurements(self, limit: int = 20) -> list[dict[str, Any]]:
        return self._all("SELECT * FROM measurements ORDER BY created_at DESC LIMIT ?", (limit,))

    def running_measurement(self) -> dict[str, Any] | None:
        return self._one("SELECT * FROM measurements WHERE status IN ('running', 'cancelling') LIMIT 1")

    def get_investigation(self, inv_id: str) -> dict[str, Any] | None:
        return self._one("SELECT * FROM investigations WHERE id = ?", (inv_id,))

    # ------------------------------------------------------------------ nastavení

    def get_settings(self) -> dict[str, Any]:
        with self._lock:
            rows = self._conn.execute("SELECT key, value FROM settings").fetchall()
        return {r["key"]: json.loads(r["value"]) for r in rows}

    def put_settings(self, values: dict[str, Any]) -> None:
        with self._lock:
            self._conn.executemany(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                [(k, json.dumps(v)) for k, v in values.items()],
            )
            self._conn.commit()

    def is_empty(self) -> bool:
        with self._lock:
            runs = self._conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
            invs = self._conn.execute("SELECT COUNT(*) FROM investigations").fetchone()[0]
        return runs == 0 and invs == 0
