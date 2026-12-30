import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from threading import Lock

import config
from service.agency import initial_state, upgrade_state

_schema_lock = Lock()


def _prepare(db):
    with _schema_lock:
        if db.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
            mode = db.execute("PRAGMA journal_mode=WAL").fetchone()[0]
            if mode != "wal":
                raise RuntimeError("SQLite no pudo activar WAL en la base de la partida.")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='game'").fetchone():
            db.execute("CREATE TABLE IF NOT EXISTS game (id INTEGER PRIMARY KEY, state TEXT NOT NULL)")


def is_contention(error):
    code = getattr(error, "sqlite_errorcode", None)
    return code is not None and (code & 0xFF) in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}


@contextmanager
def game(path, *, write=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=config.SQLITE_BUSY_TIMEOUT)) as db, db:
        _prepare(db)
        if write:
            db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT state FROM game WHERE id = 1").fetchone()
        state = upgrade_state(json.loads(row[0])) if row else {**initial_state(), "needs_foundation": True}
        yield state
        if write:
            db.execute("INSERT INTO game VALUES (1, ?) ON CONFLICT(id) DO UPDATE SET state=excluded.state",
                       (json.dumps(state),))
