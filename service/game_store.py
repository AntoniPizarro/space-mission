import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from service.agency import initial_state, upgrade_state


@contextmanager
def game(path, *, write=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS game (id INTEGER PRIMARY KEY, state TEXT NOT NULL)"
        )
        if write:
            db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT state FROM game WHERE id = 1").fetchone()
        state = upgrade_state(json.loads(row[0])) if row else {**initial_state(), "needs_foundation": True}
        yield state
        if write:
            db.execute("REPLACE INTO game VALUES (1, ?)", (json.dumps(state),))
