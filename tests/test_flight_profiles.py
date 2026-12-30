import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import config
from app import app
from service.agency import AgencyError, action, advance, flight_evaluation, flight_plan, found_agency, initial_state, sync_clock
from service.flight_profiles import earth_transfer
from service.game_store import game
from service.orbital_view import snapshot
from service.orbits import COLLISION_KM, Orbit, first_approach


def blueprint(state, payload="survey-relay", actor=None):
    action(state, "design", {"nombre": "Atlas de pruebas", "propulsor": "saturn-v-sic",
                             "etapa": "saturn-v-sivb", "carga": payload}, actor=actor)
    return next(reversed(state["agencies"][actor or state["player"]]["designs"]))


def plan(design, **extra):
    return {"nombre": "Vuelo de pruebas", "vehiculo": design, "objetivo": "orbital",
            "zona": "cabo", "espera": "2", "altitud": "420", "inclinacion": "40",
            "nodo": "30", "fase": "90", "horas": "1", **extra}


def separated_launcher(state, core="electron-s1", upper="electron-s2"):
    action(state, "design", {"nombre": "Lanzador", "propulsor": core, "etapa": upper})
    reference = next(reversed(state["agencies"][state["player"]]["designs"]))
    return reference, action(state, "manufacture", {"id": reference})


class PayloadTests(unittest.TestCase):
    def test_blueprint_dimensions_cost_reservation_and_replenishment(self):
        state = initial_state()
        launcher, rocket = separated_launcher(state)
        company = state["agencies"][state["player"]]
        before = company["balance"]
        form = {"nombre": "Mapeador", "bus": "compact", "power": "solar", "communications": "relay",
                "instrument": "camera"}
        blueprint = action(state, "design_payload", form)
        payload = company["payload_designs"][blueprint]
        self.assertEqual((payload["mass"], payload["diameter"], payload["height"], payload["cost"]),
                         (131, .68, 1.27, 14_300))
        self.assertEqual(company["balance"], before)
        self.assertFalse(state["payload_units"])
        unit = action(state, "manufacture_payload", {"id": blueprint})
        draft = plan(launcher, payload_unit=unit)
        self.assertEqual(flight_evaluation(state, flight_plan(state, draft))["launch"], config.LAUNCH_FEE)
        with self.assertRaisesRegex(AgencyError, "unidad de carga"):
            action(state, "save_plan", plan(launcher, payload_unit="payload-999"))
        key = action(state, "save_plan", draft)
        action(state, "schedule_plan", {"id": key})
        self.assertTrue(state["payload_units"][unit]["reserved"])
        self.assertTrue(state["vehicles"][rocket]["reserved"])
        self.assertEqual(company["balance"], before - payload["cost"] - config.LAUNCH_FEE)
        with self.assertRaisesRegex(AgencyError, "unidad de carga"):
            action(state, "save_plan", draft)
        action(state, "abort", {"id": next(iter(state["missions"])), "motivo": "tecnico"})
        self.assertFalse(state["payload_units"][unit]["reserved"])
        self.assertFalse(state["vehicles"][rocket]["reserved"])
        self.assertEqual(company["balance"], before - payload["cost"])
        action(state, "launch_plan", {"id": action(state, "save_plan", draft)})
        self.assertNotIn(unit, state["payload_units"])
        self.assertNotIn(rocket, state["vehicles"])
        replacement = action(state, "manufacture_payload", {"id": blueprint})
        self.assertNotEqual(replacement, unit)
        self.assertEqual(state["payload_units"][replacement]["payload"], payload)

    def test_fairing_and_mass_fail_in_flight_without_confirmation(self):
        for modules, upper, phase_time, reason in (
            ({"instrument": "wide_camera"}, "electron-s2", 780, "gálibo"),
            ({"propulsion": "lander"}, "electron-kick", 600, "masa admisible"),
            ({"propulsion": "lander", "instrument": "camera"}, "electron-s2", 780, "gálibo"),
        ):
            with self.subTest(modules=modules, upper=upper):
                state = initial_state()
                launcher, rocket = separated_launcher(state, upper=upper)
                blueprint = action(state, "design_payload", {
                    "nombre": "Carga de prueba", "bus": "compact", "power": "solar",
                    "communications": "relay", **modules,
                })
                unit = action(state, "manufacture_payload", {"id": blueprint})
                company = state["agencies"][state["player"]]
                before = company["balance"]
                key = action(state, "save_plan", plan(launcher, payload_unit=unit))
                action(state, "launch_plan", {"id": key})
                flight, = state["missions"].values()
                self.assertEqual(flight["status"], "ascent")
                self.assertEqual(company["balance"], before - config.LAUNCH_FEE)
                self.assertNotIn(unit, state["payload_units"])
                self.assertNotIn(rocket, state["vehicles"])
                advance(state, phase_time - 1)
                self.assertNotEqual(flight["status"], "failed")
                advance(state, 1)
                self.assertEqual(flight["status"], "failed")
                self.assertIn(reason, flight["result"])
                self.assertFalse(state["objects"])

    def test_catalog_purchase_and_individual_hardware_checks_through_web(self):
        with TemporaryDirectory() as folder, patch.dict(
            app.config, GAME_DATABASE=Path(folder) / "game.sqlite3", TESTING=True
        ):
            path = app.config["GAME_DATABASE"]
            with game(path, write=True) as state:
                found_agency(state, {"nombre": "Compradora", "emblema": "orbit", "color": "violet"})
                launcher, _ = separated_launcher(state)
                for objective in ("earth_mapping", "relay", "resilience"):
                    action(state, "contract", {"contrato": objective})
            client = app.test_client()
            page = client.get("/agencia/payloads").text
            self.assertIn("theme-violet", page)
            self.assertIn("data-height", page)
            common = {"csrf": re.search(r'name="csrf" value="([^"]+)"', page)[1],
                      "agencia_en_control": "horizonte"}
            self.assertEqual(client.post("/orden/buy_payload", data={
                **common, "seccion": "market", "id": "survey_relay",
            }).status_code, 303)
            self.assertIn("Cartógrafo y enlace", client.get("/agencia/vehiculos").text)
            with game(path) as state:
                unit, = state["payload_units"]
                self.assertEqual(state["agencies"][state["player"]]["balance"], 435_700)
            self.assertIn(unit, client.get("/agencia/plan").text)
            response = client.post("/orden/save_plan", data={
                **common, **plan(launcher, payload_unit=unit, horas="2", objectives=[
                    "earth_mapping", "relay", "resilience",
                ]), "seccion": "plan",
            })
            self.assertEqual(response.status_code, 303)
            with game(path, write=True) as state:
                key, = state["plans"]
                action(state, "launch_plan", {"id": key})
                advance(state, 7980)
                flight, = (flight for flight in state["missions"].values() if flight["owner"] == state["player"])
                self.assertEqual(flight["status"], "completed")
                results = flight["objective_results"]
                self.assertEqual((results["earth_mapping"]["status"], results["relay"]["status"]),
                                 ("completed", "completed"))
                self.assertIn("respaldo", results["resilience"]["reason"])
                self.assertEqual(state["agencies"][state["player"]]["wins"], 2)


class FlightProfileTests(unittest.TestCase):
    def test_empty_world_and_single_unit_lifecycle(self):
        state = initial_state()
        self.assertEqual((state["objects"], state["probes"], state["vehicles"]), ({}, {}, {}))
        self.assertEqual(sum(a["controller"] == "bot" for a in state["agencies"].values()), 3)
        design = blueprint(state)
        key = action(state, "save_plan", plan(design))
        with self.assertRaisesRegex(AgencyError, "unidad lista"):
            action(state, "schedule_plan", {"id": key})
        unit = action(state, "manufacture", {"id": design})
        balance = state["agencies"][state["player"]]["balance"]
        action(state, "schedule_plan", {"id": key})
        mission = next(reversed(state["missions"]))
        self.assertTrue(state["vehicles"][unit]["reserved"])
        with self.assertRaisesRegex(AgencyError, "reservada"):
            action(state, "list_vehicle", {"id": unit, "price": "250000"})
        action(state, "abort", {"id": mission, "motivo": "tecnico"})
        self.assertFalse(state["vehicles"][unit]["reserved"])
        self.assertEqual(state["agencies"][state["player"]]["balance"], balance)
        other = action(state, "save_plan", plan(design))
        action(state, "launch_plan", {"id": other})
        self.assertNotIn(unit, state["vehicles"])
        advance(state, 4380)
        self.assertEqual(state["missions"][next(reversed(state["missions"]))]["status"], "completed")

    def test_two_successes_and_one_failure_on_the_same_flight(self):
        state = initial_state()
        design = blueprint(state)
        action(state, "manufacture", {"id": design})
        goals = ["earth_mapping", "relay", "resilience", "relay"]
        for key in set(goals):
            action(state, "contract", {"contrato": key})
        key = action(state, "save_plan", plan(design, objectives=goals))
        action(state, "launch_plan", {"id": key})
        advance(state, 4380)
        flight, = state["missions"].values()
        self.assertEqual(flight["status"], "completed")
        self.assertEqual({key: value["status"] for key, value in flight["objective_results"].items()},
                         {"earth_mapping": "completed", "relay": "completed", "resilience": "failed"})
        self.assertEqual(state["agencies"][state["player"]]["wins"], 2)
        self.assertEqual(state["contracts"]["resilience"]["entries"][state["player"]], "accepted")

    def test_transfer_arrives_in_each_frame_and_surface_requires_a_probe(self):
        self.assertGreater(earth_transfer(250, 420)["delta_v"], 0)
        self.assertEqual(earth_transfer(420, 420)["seconds"], 0)
        for profile, destination, center in (
            ("transfer", "", "Earth"), ("escape", "", "Sun"), ("visit", "Mars", "Mars"),
            ("visit", "Venus", "Venus"), ("visit", "Phobos", "Phobos"), ("visit", "Europa", "Europa"),
            ("visit", "Ceres", "Ceres"), ("visit", "Halley", "Halley"), ("surface", "Moon", "Moon"),
        ):
            with self.subTest(profile=profile, destination=destination):
                state = initial_state()
                state["agencies"][state["player"]]["balance"] = 200_000_000
                design = blueprint(state, "surface-probe" if profile == "surface" else "capstone")
                action(state, "manufacture", {"id": design})
                key = action(state, "save_plan", plan(design, objetivo=profile, destination=destination))
                action(state, "launch_plan", {"id": key})
                flight_id, = state["missions"]
                flight = state["missions"][flight_id]
                advance(state, 780, coalesce=True)
                self.assertEqual(flight["status"], "transfer")
                self.assertNotIn(flight_id, state["objects"])
                advance(state, flight["arrival"] - state["time"], coalesce=True)
                if profile == "surface":
                    self.assertEqual(state["probes"][flight_id]["body"], center)
                    self.assertEqual(snapshot(state)["probes"][0]["body"], "301")
                else:
                    orbit = Orbit(**state["objects"][flight_id]["orbit"])
                    self.assertEqual(orbit.body, center)
                    if center != "Earth":
                        terrestrial = Orbit(orbit.altitude, 40, 30, 90, orbit.epoch)
                        self.assertIsNone(first_approach(orbit, terrestrial, orbit.epoch, orbit.epoch, COLLISION_KM))
                advance(state, 3600, coalesce=True)
                self.assertEqual(flight["status"], "completed")
        state = initial_state()
        design = blueprint(state)
        action(state, "manufacture", {"id": design})
        key = action(state, "save_plan", plan(design, objetivo="surface", destination="Moon"))
        with self.assertRaisesRegex(AgencyError, "riesgo de fallo"):
            action(state, "launch_plan", {"id": key})

    def test_high_warp_never_replays_turns_left_behind(self):
        state = initial_state()
        calls = []

        def capture(actor, *_):
            calls.append(actor)
            return "esperar", "prueba"

        state.update(wall=1000, warp=100000)
        sync_clock(state, 1005, decide=capture)
        self.assertEqual(state["time"], 500000)
        self.assertCountEqual(calls, ["aurora", "meridiano", "zenit"])
        self.assertTrue(all(a["next_turn"] > state["time"] for a in state["agencies"].values()
                            if a["controller"] == "bot"))
        sync_clock(state, 1005, decide=capture)
        self.assertEqual(len(calls), 3)

    def test_market_does_not_disclose_parts_and_purchase_cannot_be_replayed(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "game.sqlite3"
            with game(path, write=True) as state:
                found_agency(state, {"nombre": "Compradora", "emblema": "orbit", "color": "violet"})
                seller = "zenit"
                design = blueprint(state, actor=seller)
                unit = action(state, "manufacture", {"id": design}, actor=seller)
                action(state, "list_vehicle", {"id": unit, "price": "225000"}, actor=seller)
                seller_before = state["agencies"][seller]["balance"]
            with patch.dict(app.config, GAME_DATABASE=path, TESTING=True):
                client = app.test_client()
                page = client.get("/agencia/market").text
                self.assertIn("theme-violet", page)
                self.assertIn("Atlas de pruebas", page)
                self.assertNotIn("saturn-v-sic", page)
                self.assertNotIn("survey-relay", page)
                fields = {"id": unit, "csrf": re.search(r'name="csrf" value="([^"]+)"', page)[1],
                          "seccion": "market", "agencia_en_control": "horizonte",
                          "seller": seller, "price": "250000"}
                self.assertIn("La oferta ha cambiado", client.post("/orden/buy_vehicle", data=fields,
                                                                  follow_redirects=True).text)
                fields["price"] = "225000"
                self.assertEqual(client.post("/orden/buy_vehicle", data=fields).status_code, 303)
                self.assertIn("no está a la venta", client.post("/orden/buy_vehicle", data=fields,
                                                               follow_redirects=True).text)
            with game(path) as state:
                self.assertEqual(state["agencies"][seller]["balance"], seller_before + 225000)
                self.assertEqual(state["agencies"][state["player"]]["balance"], 275000)
                self.assertEqual(state["vehicles"][unit]["owner"], state["player"])
                self.assertIsNone(state["vehicles"][unit]["blueprint"])
                key = action(state, "save_plan", plan(unit))
                action(state, "launch_plan", {"id": key})
                self.assertNotIn(unit, state["vehicles"])
                self.assertEqual(state["agencies"][state["player"]]["balance"], 275000)
