import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from math import floor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app import app
from service.agency import found_agency, sync_clock, upkeep
from service.game_store import game


class GameStoreTests(unittest.TestCase):
    def test_concurrent_ticks_and_orders_commit_without_lost_updates(self):
        for warp in (1000, 100000):
            with self.subTest(warp=warp):
                self.check_concurrent_clock(warp)

    def check_concurrent_clock(self, warp):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "game.sqlite3"
            with game(path, write=True) as state:
                found_agency(state, {"nombre": "Pruebas", "emblema": "orbit", "color": "blue"})
                state.update(warp=warp, wall=100)
                hourly = upkeep(state["agencies"][state["player"]])

            def tick(_):
                with game(path, write=True) as state:
                    sync_clock(state, state["wall"] + .5)

            def order(_):
                with game(path, write=True) as state:
                    state["agencies"][state["player"]]["balance"] -= 3000
                    # A second connection can read the last committed snapshot.
                    with game(path) as snapshot:
                        self.assertEqual(snapshot["agencies"][state["player"]]["balance"],
                                         state["agencies"][state["player"]]["balance"] + 3000)

            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(lambda i: tick(i) if i % 2 else order(i), range(32)))
            with game(path) as state:
                self.assertEqual(state["time"], 8 * warp)
                self.assertEqual(state["agencies"][state["player"]]["balance"],
                                 500_000 - 48_000 - floor(hourly * 8 * warp / 3600))
                self.assertTrue(any(mission["owner"] == "aurora" for mission in state["missions"].values()))

    def test_busy_writer_returns_retryable_response_and_rolls_back(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "game.sqlite3"
            with game(path, write=True) as state:
                found_agency(state, {"nombre": "Pruebas", "emblema": "orbit", "color": "blue"})
            with patch.dict(app.config, GAME_DATABASE=path), patch("config.SQLITE_BUSY_TIMEOUT", .01):
                client = app.test_client()
                with client.session_transaction() as session:
                    session["csrf"] = "test"
                with self.assertRaisesRegex(ValueError, "rollback"):
                    with game(path, write=True) as state:
                        state["warp"] = 1000
                        response = client.post("/reloj?seccion=control", headers={
                            "X-Agency-Token": "test", "X-Agency-Context": "horizonte",
                        })
                        self.assertEqual((response.status_code, response.headers["Retry-After"]), (503, "1"))
                        raise ValueError("rollback")
            with game(path) as state:
                self.assertEqual(state["warp"], 0)
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0], "wal")
