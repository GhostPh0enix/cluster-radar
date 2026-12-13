"""Profily dat (spec 52): „Ukázková“ (radar.db, výchozí) a „Čistá“ (radar-cista.db) vedle sebe.

Každý profil je samostatný SQLite soubor ve stejném adresáři jako DB_PATH: `radar.db` = `ukazka`,
`radar-<jméno>.db` = ostatní. Aktivní profil je v souboru `active-profile` vedle DB (přežije restart).
Přepnutí vymění soubor v jediném objektu `Database` (`db.switch`), který drží všechny moduly i vlákna na pozadí.
Demo režim plní ukázkovými daty jen profil `ukazka`.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .db import Database

DEFAULT = "ukazka"
CLEAN = "cista"
LABELS = {DEFAULT: "Ukázková", CLEAN: "Čistá"}
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
MARKER = "active-profile"
STALE = "Přerušeno: web se restartoval nebo se přepnula data."


class Profiles:
    def __init__(self, base: Path):
        self.base = base
        self.memory = str(base) == ":memory:"
        self._active = DEFAULT if self.memory else self._read_marker()

    # ------------------------------------------------------------------ soubory

    def db_file(self, name: str) -> Path:
        if self.memory:
            return self.base
        if name == DEFAULT:
            return self.base
        return self.base.with_name(f"{self.base.stem}-{name}{self.base.suffix or '.db'}")

    @property
    def marker(self) -> Path:
        return self.base.parent / MARKER

    def _read_marker(self) -> str:
        try:
            name = self.marker.read_text(encoding="utf-8").strip()
        except OSError:
            return DEFAULT
        return name if NAME.match(name) else DEFAULT

    def _write_marker(self, name: str) -> None:
        if self.memory:
            return
        self.marker.parent.mkdir(parents=True, exist_ok=True)
        self.marker.write_text(name + "\n", encoding="utf-8")

    @property
    def active(self) -> str:
        return self._active

    def names(self) -> list[str]:
        """Známé profily: ukazka, cista a další soubory radar-<jméno>.db v adresáři."""
        names = [DEFAULT, CLEAN]
        if not self.memory and self.base.parent.is_dir():
            prefix, suffix = f"{self.base.stem}-", self.base.suffix or ".db"
            for f in sorted(self.base.parent.glob(f"{prefix}*{suffix}")):
                name = f.name[len(prefix):-len(suffix)]
                if NAME.match(name) and name not in names:
                    names.append(name)
        if self._active not in names:
            names.append(self._active)
        return names

    def payload(self) -> dict[str, Any]:
        return {
            "active": self._active,
            "profiles": [{"name": n, "label": LABELS.get(n, n), "active": n == self._active} for n in self.names()],
        }

    def set_active(self, name: str) -> None:
        self._active = name
        self._write_marker(name)

    def delete_file(self, name: str) -> None:
        path = self.db_file(name)
        for p in (path, *(path.with_name(path.name + s) for s in ("-journal", "-wal", "-shm"))):
            p.unlink(missing_ok=True)


class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=32)


class ResetIn(BaseModel):
    name: str = Field(default=CLEAN, min_length=1, max_length=32)
    confirm: bool = False


def register(app: FastAPI, db: Database, profiles: Profiles, auth: list, demo: bool,
             seed: Callable[[Database], None]) -> None:
    def ensure_idle() -> None:
        running = db.busy()
        if running:
            raise HTTPException(409, "Nejdřív počkejte, až doběhne kontrola, dotaz na agenta nebo měření.")

    def valid(name: str) -> str:
        name = name.strip().lower()
        if not NAME.match(name):
            raise HTTPException(422, "Neplatné jméno dat (malá písmena, číslice, pomlčka).")
        return name

    def seed_if_needed(name: str) -> None:
        if demo and name == DEFAULT and db.is_empty():
            seed(db)

    @app.get("/api/profile", dependencies=auth)
    def get_profile() -> dict[str, Any]:
        return profiles.payload()

    @app.put("/api/profile", dependencies=auth)
    def put_profile(body: ProfileIn) -> dict[str, Any]:
        name = valid(body.name)
        if name == profiles.active:
            return profiles.payload()
        ensure_idle()
        db.switch(profiles.db_file(name))  # nový profil = nový prázdný soubor
        db.abort_running(STALE)
        profiles.set_active(name)
        seed_if_needed(name)
        return profiles.payload()

    @app.post("/api/profile/reset", dependencies=auth)
    def reset_profile(body: ResetIn) -> dict[str, Any]:
        name = valid(body.name)
        if name == DEFAULT and not demo:
            # Mimo demo jsou v radar.db skutečná data z clusteru: tlačítkem se nemažou.
            raise HTTPException(400, "Ukázková data nejde vyprázdnit.")
        if name == profiles.active:
            if not body.confirm:
                raise HTTPException(409, "Data jsou právě aktivní, vyprázdnění potvrďte (confirm).")
            ensure_idle()
            db.wipe()
            seed_if_needed(name)  # ukázková data v demo režimu = znovu naplnit
        else:
            profiles.delete_file(name)
        return profiles.payload()

    app.state.profiles = profiles
