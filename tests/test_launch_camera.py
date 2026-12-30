import json
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app import app
from service.agency import action, advance, found_agency, initial_state
from service.game_store import game
from service.launch_camera import SAMPLES, camera_frame, snapshot


def launch(state, *, upper="electron-s2", payload="telemetry_probe", **extra):
    action(state, "design", {"nombre": "Lanzador", "propulsor": extra.pop("core", "electron-s1"), "etapa": upper})
    design = next(reversed(state["agencies"][state["player"]]["designs"]))
    action(state, "manufacture", {"id": design})
    unit = action(state, "buy_payload", {"id": payload})
    key = action(state, "save_plan", {
        "nombre": "Vuelo con cámara", "vehiculo": design, "payload_unit": unit, "objetivo": "orbital", "zona": "cabo",
        "espera": "2", "altitud": "420", "inclinacion": "40", "nodo": "30", "fase": "90", "horas": "1", **extra})
    action(state, "launch_plan", {"id": key, "aceptar": "si"})
    return next(reversed(state["missions"]))


def frame(state, key=None):
    return snapshot(state, key)["frames"][0]


class LaunchCameraTests(unittest.TestCase):
    def test_orbital_flight_follows_real_milestones(self):
        state = initial_state()
        self.assertIsNone(snapshot(state))
        key = launch(state)
        current = frame(state)
        self.assertEqual((current["phase"], current["camera"], current["throttle"], current["smoke"]),
                         ("liftoff", "pad", 1, 1))
        seen = []
        for seconds, phase in ((60, "ascent"), (100, "staging"), (440, "insertion"), (180, "orbit")):
            advance(state, seconds)
            current = frame(state)
            seen.append(current["altitude"])
            self.assertEqual(current["phase"], phase)
        self.assertEqual(seen, sorted(seen))
        self.assertEqual((current["altitude"], current["throttle"], current["legs"]), (420, 0, 0))
        advance(state, 3600)
        self.assertEqual((state["missions"][key]["status"], frame(state)["phase"]), ("completed", "orbit"))
        del state["objects"][key]
        self.assertEqual(frame(state)["phase"], "gone")

    def test_scheduled_flight_ignites_before_liftoff_and_cancels_out_of_view(self):
        state = initial_state()
        key = launch(state)
        flight = {**state["missions"][key], "status": "scheduled", "start": 100}
        self.assertEqual([camera_frame(flight, time)["phase"] for time in (90, 97)], ["pad", "ignition"])
        self.assertEqual([camera_frame(flight, time)["throttle"] for time in (90, 95, 100)], [0, 0, 1])
        state["missions"] = {"1": {**flight, "status": "aborted", "ended": 50}}
        del state["missions"]["1"]["launched_at"]
        self.assertIsNone(snapshot(state))

    def test_suborbital_return_deploys_legs_only_before_touchdown(self):
        state = initial_state()
        key = launch(state, upper="ninguna", objetivo="suborbital")
        expected = ((300, "descent", 0, 0), (535, "descent", 0, 0), (10, "landing", .5, 0), (10, "landing", 1, 1))
        for seconds, phase, legs, throttle in expected:
            advance(state, seconds)
            current = frame(state)
            self.assertEqual((current["phase"], current["throttle"]), (phase, throttle))
            self.assertAlmostEqual(current["legs"], legs)
        advance(state, 45)
        current = frame(state)
        self.assertEqual(state["missions"][key]["status"], "completed")
        self.assertEqual((current["phase"], current["altitude"], current["legs"], current["throttle"]), ("landed", 0, 1, 0))

    def test_failed_return_impacts_without_legs(self):
        state = initial_state()
        key = launch(state, core="saturn-v-sic", upper="ninguna")
        advance(state, 780)
        self.assertEqual((state["missions"][key]["status"], frame(state)["phase"]), ("flight", "fall"))
        advance(state, 580)
        current = frame(state)
        self.assertEqual((current["legs"], current["throttle"], current["release"]), (0, 0, 0))
        advance(state, 20)
        current = frame(state)
        self.assertEqual((state["missions"][key]["status"], current["phase"], current["altitude"]), ("failed", "impact", 0))
        self.assertGreater(current["burst"], 0)
        self.assertFalse(state["vehicles"])

    def test_physical_failure_and_abort_stop_the_engines(self):
        state = initial_state()
        key = launch(state, upper="electron-kick", payload="surface_probe")
        advance(state, 600)
        current = frame(state)
        self.assertEqual((state["missions"][key]["status"], current["phase"], current["throttle"]), ("failed", "breakup", 0))
        self.assertGreater(current["altitude"], 0)

        state = initial_state()
        key = launch(state)
        advance(state, 100)
        self.assertEqual(frame(state)["throttle"], 1)
        action(state, "abort", {"id": key, "motivo": "tecnico"})
        height = frame(state)["altitude"]
        self.assertEqual((frame(state)["phase"], frame(state)["throttle"], frame(state)["burst"]), ("abort", 0, 0))
        advance(state, 30)
        self.assertLess(frame(state)["altitude"], height)
        advance(state, 600)
        self.assertEqual((frame(state)["phase"], frame(state)["altitude"]), ("impact", 0))

    def test_surface_probe_lands_on_its_destination(self):
        state = initial_state()
        state["agencies"][state["player"]]["balance"] = 5_000_000
        key = launch(state, core="saturn-v-sic", upper="saturn-v-sivb", payload="surface_probe",
                     objetivo="surface", destination="Moon")
        flight = state["missions"][key]
        self.assertIsNone(flight["failure"])
        advance(state, flight["arrival"] - 605)
        state["warp"] = 1000
        view = snapshot(state)
        self.assertEqual((view["body"]["id"], view["frames"][-1]["time"]), ("Earth", flight["arrival"] - 600))
        advance(state, 575)
        view = snapshot(state)
        self.assertEqual((view["body"]["id"], view["frames"][0]["phase"], view["frames"][0]["legs"]), ("Moon", "landing", 1))
        advance(state, 30)
        self.assertEqual((flight["status"], frame(state)["phase"], frame(state)["altitude"]), ("surface", "landed", 0))

    def test_warp_keeps_payload_bounded_and_never_passes_a_milestone(self):
        for warp, expected in ((0, 1), (1, SAMPLES + 1), (1000, SAMPLES + 1), (100000, SAMPLES + 1)):
            with self.subTest(warp=warp):
                state = initial_state()
                key = launch(state)
                state["warp"] = warp
                before = json.dumps(state)
                view = snapshot(state)
                self.assertEqual(json.dumps(state), before)
                self.assertEqual(len(view["frames"]), expected)
                self.assertLessEqual(view["frames"][-1]["time"], state["missions"][key]["insertion"])

    def test_console_serves_own_flights_only(self):
        with TemporaryDirectory() as folder, patch.dict(
            app.config, GAME_DATABASE=Path(folder) / "game.sqlite3", TESTING=True
        ):
            path = app.config["GAME_DATABASE"]
            with game(path, write=True) as state:
                found_agency(state, {"nombre": "Camarógrafa", "emblema": "orbit", "color": "violet"})
            client = app.test_client()
            self.assertNotIn("launch-camera.js", client.get("/agencia/control").text)
            with game(path, write=True) as state:
                own = launch(state)
                rival = "ajena"
                state["missions"][rival] = {**state["missions"][own], "owner": "aurora"}
            page = client.get("/agencia/control").text
            self.assertIn("launch-camera.js", page)
            self.assertNotIn("launch-camera.js", client.get("/agencia/plan").text)
            headers = {"X-Agency-Token": re.search(r'name="agency-token" content="([^"]+)"', page)[1],
                       "X-Agency-Context": "horizonte"}
            view = client.post(f"/reloj?seccion=control&vuelo={rival}", headers=headers).json["launch_view"]
            self.assertEqual((view["id"], [flight["id"] for flight in view["flights"]]), (own, [own]))
            self.assertNotIn("electron-s1", json.dumps(view))
            self.assertNotIn("launch_view", client.post("/reloj?seccion=plan", headers=headers).json)


if __name__ == "__main__":
    unittest.main()
