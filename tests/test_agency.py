import json
import re
from copy import deepcopy
from datetime import datetime, timezone
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app import app
from service.agency import (
    AgencyError, action, advance, compare_objects, flight_evaluation, flight_plan, forecast, found_agency,
    initial_state, launch_slot, sync_clock, upgrade_state, valuation,
)
from service.bot_decisions import choose_by_utility, decision_prompt
from service.calculations import resale_price
from service.game_store import game
from service.orbits import COLLISION_KM, Orbit, first_approach
from service.sim_date import CELESTIAL_EPOCH, simulated_date


def plan(**changes):
    return {
        "nombre": "Misión Alfa", "vehiculo": "1", "objetivo": "orbital",
        "espera": "0", "altitud": "420", "inclinacion": "51.6", "nodo": "0",
        "fase": "90", "horas": "6", **changes,
    }


def add_reference_objects(state):
    state["objects"].update(
        atlas={"name": "Atlas-1", "orbit": vars(Orbit(420, 51.6, 0, 0, 780)), "remove": None, "mission": None},
        vela={"name": "Vela-3", "orbit": vars(Orbit(610, 74, 90, 160, 0)), "remove": None, "mission": None,
              "kind": "Residuo orbital"},
    )


class LaunchPlanningTests(unittest.TestCase):
    def setUp(self):
        self.state = initial_state()
        self.player = self.state["agencies"][self.state["player"]]
        self.design = {"nombre": "Alfa", "propulsor": "electron-s1", "etapa": "electron-s2", "carga": "capstone"}
        action(self.state, "design", self.design)

    def test_plan_is_independent_and_requires_a_reason_to_cancel(self):
        balance = self.player["balance"]
        key = action(self.state, "save_plan", plan(zona="cabo"))
        draft = self.state["plans"][key]
        self.assertEqual((draft["status"], self.player["balance"]), ("pending", balance))
        self.assertEqual(self.state["missions"], {})
        self.assertEqual(launch_slot(self.state, "cabo", 0), 0)
        with self.assertRaisesRegex(AgencyError, "tu agencia"):
            action(self.state, "cancel_plan", {"id": key, "motivo": "tecnico"}, actor="aurora")
        with self.assertRaisesRegex(AgencyError, "Escribe un motivo"):
            action(self.state, "cancel_plan", {"id": key, "motivo": "otros", "detalle": " "})
        action(self.state, "cancel_plan", {"id": key, "motivo": "otros", "detalle": "Revisión de la carga"})
        self.assertEqual((draft["status"], draft["reason"]), ("cancelled", "Otros: Revisión de la carga"))
        self.assertEqual(self.state["missions"], {})

    def test_zone_is_shared_and_prelaunch_cancellation_releases_the_reservation(self):
        action(self.state, "manufacture", {"id": "1"})
        key = action(self.state, "save_plan", plan(zona="cabo"))
        action(self.state, "schedule_plan", {"id": key, "aceptar": "si"})
        mission_id, mission = next(iter(self.state["missions"].items()))
        self.assertEqual((mission["start"], self.state["plans"][key]["status"]), (60, "scheduled"))
        action(self.state, "design", self.design, actor="zenit")
        rival_design = next(iter(self.state["agencies"]["zenit"]["designs"]))
        action(self.state, "manufacture", {"id": rival_design}, actor="zenit")
        rival = action(self.state, "save_plan", plan(zona="cabo", vehiculo=rival_design), actor="zenit")
        with self.assertRaisesRegex(AgencyError, "no admite un despegue ahora"):
            action(self.state, "launch_plan", {"id": rival}, actor="zenit")
        self.assertEqual(launch_slot(self.state, "cabo", 60), 60 + 4 * 3600)
        self.assertEqual(launch_slot(self.state, "kourou", 60), 60)
        action(self.state, "abort", {"id": mission_id, "motivo": "meteorologia"})
        self.assertEqual(self.state["plans"][key]["status"], "cancelled")
        action(self.state, "launch_plan", {"id": rival, "aceptar": "si"}, actor="zenit")
        self.assertEqual(self.state["plans"][rival]["status"], "launched")
        launched_id = next(reversed(self.state["missions"]))
        action(self.state, "abort", {"id": launched_id, "motivo": "tecnico"}, actor="zenit")
        self.assertEqual(launch_slot(self.state, "cabo", 4 * 3600 - 1), 4 * 3600)

    def test_zenit_can_plan_and_schedule_using_the_same_rules(self):
        for rival in ("aurora", "meridiano"):
            self.state["agencies"][rival]["next_turn"] = 6 * 3600
        advance(self.state, 4 * 3600)
        mission, = self.state["missions"].values()
        scheduled = self.state["plans"][mission["plan_id"]]
        self.assertEqual((scheduled["status"], scheduled["owner"], mission["site"]),
                         ("scheduled", "zenit", "vandenberg"))
        advance(self.state, 120)
        self.assertEqual(scheduled["status"], "launched")


class SimulationTests(unittest.TestCase):
    def setUp(self):
        self.state = initial_state()
        action(self.state, "design", {
            "nombre": "Alfa", "propulsor": "electron-s1", "etapa": "electron-s2", "carga": "capstone",
        })
        action(self.state, "manufacture", {"id": "1"})

    def test_insertion_and_six_simulated_hours_then_object_stays_in_orbit(self):
        action(self.state, "launch", plan())
        mission = self.state["missions"]["2"]
        advance(self.state, 599)
        self.assertEqual(mission["status"], "ascent")
        advance(self.state, 1)
        self.assertEqual(mission["status"], "insertion")
        advance(self.state, 180)
        self.assertEqual(mission["status"], "orbit")
        self.assertAlmostEqual(mission["period"] / 60, 92.8, delta=0.5)
        advance(self.state, 6 * 3600 - 1)
        self.assertEqual(mission["status"], "orbit")
        advance(self.state, 1)
        self.assertEqual(mission["status"], "completed")
        self.assertIn("2", self.state["objects"])
        action(self.state, "deorbit", {"id": "2"})
        advance(self.state, 1799)
        self.assertIn("2", self.state["objects"])
        advance(self.state, 1)
        self.assertNotIn("2", self.state["objects"])

    def test_suborbital_recovery_and_unattainable_orbit_create_no_objects(self):
        action(self.state, "launch", plan(objetivo="suborbital", altitud=""))
        advance(self.state, 900)
        self.assertEqual(self.state["missions"]["2"]["status"], "completed")
        action(self.state, "manufacture", {"id": "1"})
        action(self.state, "launch", plan(altitud="2000", aceptar="si"))
        advance(self.state, 780)
        self.assertEqual(self.state["missions"]["3"]["status"], "flight")
        advance(self.state, 600)
        self.assertEqual(self.state["missions"]["3"]["status"], "failed")
        self.assertFalse(self.state["objects"])

    def test_warning_requires_confirmation_and_collision_pauses_warp_at_insertion(self):
        add_reference_objects(self.state)
        risky = plan(fase="0")
        preview = forecast(self.state, flight_plan(self.state, risky))
        self.assertEqual(preview, [("Atlas-1", 780, 780)])
        with self.assertRaisesRegex(AgencyError, "encuentro"):
            action(self.state, "launch", risky)
        action(self.state, "launch", {**risky, "aceptar": "si"})
        sync_clock(self.state, 100)
        action(self.state, "warp", {"ritmo": "1000"})
        sync_clock(self.state, 101)
        self.assertEqual(self.state["time"], 780)
        self.assertEqual(self.state["warp"], 0)
        self.assertEqual(self.state["missions"]["2"]["status"], "collision")
        self.assertEqual(set(self.state["objects"]), {"vela"})

    def test_cross_plane_collision_between_ticks_and_safe_different_radius(self):
        a = Orbit(420, 20, 0, 0, 502.1234)
        b = Orbit(420, 105, 0, 0, 502.1234)
        hit = first_approach(a, b, 0, 1000, COLLISION_KM)
        self.assertIsNotNone(hit)
        self.assertAlmostEqual(hit[0], 502.1234, delta=0.03)
        self.assertIsNone(first_approach(a, Orbit(421, 105, 0, 0, 502.1234), 0, 1000, COLLISION_KM))
        safe = Orbit(420, 20, 0, 90, 502.1234)
        self.assertIsNone(first_approach(a, safe, 0, 86400, COLLISION_KM))

    def test_contract_credits_staff_capacity_and_disconnected_clock(self):
        advance(self.state, 3600)
        action(self.state, "alliance", {"socio": "aurora"})
        self.assertFalse(self.state["agencies"]["horizonte"]["alliance"])
        advance(self.state, 3600)
        player = self.state["agencies"]["horizonte"]
        self.assertEqual(player["alliance"], "aurora")
        self.assertEqual(self.state["agencies"]["aurora"]["alliance"], "horizonte")
        # Aurora is already on its way: an immediate player launch can still beat it.
        action(self.state, "contract", {"contrato": "microgravedad"})
        action(self.state, "launch", plan(objetivo="suborbital", contrato="microgravedad"))
        with self.assertRaisesRegex(AgencyError, "operaciones"):
            action(self.state, "fire", {"puesto": "operaciones"})
        sync_clock(self.state, 10)
        action(self.state, "warp", {"ritmo": "1000"})
        sync_clock(self.state, 30)
        self.assertEqual(self.state["time"], 7200)
        self.assertEqual(self.state["warp"], 0)
        advance(self.state, 900)
        self.assertEqual(self.state["contracts"]["microgravedad"]["state"], "won")
        self.assertEqual(player["balance"], 500_000 - 2 * 645 - 10_000 - 50_000 - 161 + 79_200)
        advance(self.state, 120)
        self.assertEqual(self.state["agencies"]["aurora"]["wins"], 0)
        self.assertEqual(self.state["contracts"]["microgravedad"]["winner"], "horizonte")

    def test_bots_run_in_simulated_time_and_win_against_an_idle_player(self):
        action(self.state, "contract", {"contrato": "microgravedad"})
        chunked = deepcopy(self.state)
        advance(self.state, 3 * 3600)
        self.assertEqual(self.state["contracts"]["microgravedad"]["winner"], "aurora")
        advance(self.state, 3 * 3600)
        for _ in range(216):
            advance(chunked, 100)
        self.assertEqual(self.state["missions"], chunked["missions"])
        self.assertEqual(self.state["contracts"], chunked["contracts"])
        self.assertEqual(self.state["events"], chunked["events"])
        self.assertGreater(self.state["agencies"]["aurora"]["wins"], 0)
        self.assertGreater(self.state["agencies"]["meridiano"]["wins"], 0)
        orbital = next(key for key, obj in self.state["objects"].items() if obj.get("owner") == "meridiano")
        with self.assertRaisesRegex(AgencyError, "No puedes retirar"):
            action(self.state, "deorbit", {"id": orbital})
        with self.assertRaisesRegex(AgencyError, "tu agencia"):
            action(self.state, "abort", {"id": orbital})
        self.assertEqual(self.state["offers"]["horizonte"], "meridiano")
        action(self.state, "alliance_reply", {"respuesta": "aceptar"})
        self.assertEqual(self.state["agencies"]["meridiano"]["alliance"], "horizonte")

    def test_player_forecast_includes_a_rival_launch_in_the_same_orbit(self):
        action(self.state, "design", {
            "nombre": "Rival", "propulsor": "electron-s1", "etapa": "electron-s2", "carga": "capstone",
        }, actor="meridiano")
        action(self.state, "manufacture", {"id": "2"}, actor="meridiano")
        action(self.state, "launch", plan(vehiculo="2", nombre="Vuelo rival", altitud="440"), actor="meridiano")
        risky = plan(altitud="440")
        self.assertEqual(forecast(self.state, flight_plan(self.state, risky)), [("Vuelo rival", 780, 780)])
        action(self.state, "launch", {**risky, "aceptar": "si"})
        advance(self.state, 1000)
        self.assertEqual(self.state["time"], 780)
        self.assertEqual([m["status"] for m in self.state["missions"].values()], ["collision", "collision"])

    def test_migration_preserves_existing_plan_and_player_data(self):
        action(self.state, "launch", plan())
        old = deepcopy(self.state)
        player = old.pop("agencies")["horizonte"]
        player["designs"]["1"].update(core="ligero", upper="estandar", payload="sonda")
        old.pop("player")
        old.pop("offers")
        old.update({key: player[key] for key in ("name", "balance", "upkeep_fraction", "staff", "alliance", "designs")})
        old["missions"]["2"].pop("owner")
        self.assertEqual(upgrade_state(old), upgrade_state(upgrade_state(old)))
        self.assertEqual(old["agencies"]["horizonte"]["balance"], 450_000)
        self.assertEqual(old["missions"]["2"]["owner"], "horizonte")
        with self.assertRaisesRegex(AgencyError, "piezas retiradas"):
            flight_plan(old, plan(), preview=True)
        advance(old, 780)
        self.assertEqual(old["objects"]["2"]["owner"], "horizonte")

    def test_contract_preview_before_enrollment_compares_cost_and_wait(self):
        form = plan(objetivo="suborbital", contrato="microgravedad", espera="60")
        quote = flight_evaluation(self.state, flight_plan(self.state, form, preview=True))
        self.assertEqual(quote["seconds"], 4500)
        self.assertEqual(quote["overhead"], 807)
        self.assertEqual(quote["net_if_won"], 71193)
        self.assertEqual(quote["net_without_prize"], -807)
        self.assertEqual(quote["net_if_waiting_same_time"], -807)
        self.assertEqual(quote["gain_vs_waiting_if_won"], 72000)
        with self.assertRaisesRegex(AgencyError, "inscritas"):
            action(self.state, "launch", form)
        self.assertFalse(self.state["contracts"])
        advance(self.state, 7200)
        contested = flight_evaluation(self.state, flight_plan(self.state, form, preview=True))
        self.assertEqual(contested["rival_finish"], 8220)
        self.assertTrue(contested["rival_ahead"])

    def test_calculator_finds_a_future_impact_and_respects_retirement(self):
        add_reference_objects(self.state)
        self.state["objects"]["vela"]["orbit"] = {
            "altitude": 420, "inclination": 40, "node": 0, "phase": 0, "epoch": 780,
        }
        found = compare_objects(self.state, "atlas", "vela", 24)
        self.assertAlmostEqual(found["impact"], 780, delta=0.1)
        self.state["objects"]["vela"]["remove"] = 600
        self.assertIsNone(compare_objects(self.state, "atlas", "vela", 24)["impact"])

    def test_bot_uses_only_validated_choices_and_can_wait_without_spending(self):
        def wait(actor, scope, context, options, default):
            self.assertEqual(actor, "aurora")
            self.assertEqual(options["volar_105_0"]["net_if_won"], 35317)
            self.assertEqual(options["volar_105_0"]["encuentros_previstos"], 0)
            return "esperar", "modelo de prueba"

        advance(self.state, 7200, decide=wait)
        self.assertFalse(self.state["contracts"])
        self.assertFalse(self.state["missions"])
        self.assertEqual(self.state["agencies"]["aurora"]["balance"], 498710)


class BankruptcyTests(unittest.TestCase):
    def setUp(self):
        self.state = initial_state()
        self.player = self.state["agencies"]["horizonte"]
        action(self.state, "design", {
            "nombre": "Alfa", "propulsor": "electron-s1", "etapa": "electron-s2", "carga": "capstone",
        })
        action(self.state, "manufacture", {"id": "1"})
        action(self.state, "launch", plan())

    def bankrupt(self):
        advance(self.state, 780)
        self.player["balance"] = 645
        advance(self.state, 24 * 3600)

    def refound(self):
        found_agency(self.state, {"nombre": "Fénix", "emblema": "comet", "color": "gold"})
        return self.state["agencies"][self.state["player"]]

    def test_insolvency_stops_the_clock_at_the_same_instant_for_any_tick_size(self):
        advance(self.state, 780)
        self.player.update(balance=645, upkeep_fraction=0)
        self.state["contracts"]["observacion"] = {
            "state": "open", "deadline": 1e6, "entries": {"horizonte": "accepted"}, "winner": None, "reopen": None,
        }
        self.player["alliance"], self.state["agencies"]["aurora"]["alliance"] = "aurora", "horizonte"
        self.state["offers"] = {"horizonte": "meridiano"}
        chunked = deepcopy(self.state)
        advance(self.state, 24 * 3600)
        for _ in range(60):
            advance(chunked, 97)
        for state in (self.state, chunked):
            for agency in state["agencies"].values():
                agency["upkeep_fraction"] = round(agency["upkeep_fraction"], 6)
        self.assertEqual(self.state, chunked)
        self.assertAlmostEqual(self.state["time"], 780 + 646 / 645 * 3600, delta=2)
        self.assertEqual(self.player["closed_reason"], "quiebra")
        self.assertEqual(self.state["missions"]["2"]["status"], "aborted")
        self.assertEqual(self.state["objects"]["2"]["owner"], "horizonte")
        self.assertFalse(self.state["agencies"]["aurora"]["alliance"] or self.state["offers"])
        self.assertFalse(self.state["contracts"]["observacion"]["entries"])
        with self.assertRaisesRegex(AgencyError, "inoperativa"):
            action(self.state, "deorbit", {"id": "2"})

    def test_prize_at_the_last_moment_avoids_bankruptcy(self):
        self.state["contracts"]["observacion"] = {
            "state": "open", "deadline": 1e6, "entries": {"horizonte": "assigned"}, "winner": None, "reopen": None,
        }
        mission = self.state["missions"]["2"]
        mission.update(contract="observacion", contract_deadline=1e6, objectives={"observacion": 1e6})
        advance(self.state, 780)
        self.player.update(balance=645, upkeep_fraction=0)
        mission["end"] = 780 + 3606
        advance(self.state, 3700)
        self.assertNotIn("closed_at", self.player)
        self.assertGreater(self.player["balance"], 150_000)

    def test_refounding_keeps_the_world_and_old_satellite_can_still_collide(self):
        add_reference_objects(self.state)
        self.bankrupt()
        closed_at = self.state["time"]
        founded = self.refound()
        self.assertEqual((founded["balance"], self.state["time"]), (250_000, closed_at))
        self.assertIn("horizonte", self.state["agencies"])
        advance(self.state, 3600)
        self.assertEqual(self.player["balance"], 0)
        self.assertEqual(founded["balance"], 250_000 - 645)
        self.state["objects"]["vela"]["orbit"] = dict(self.state["objects"]["2"]["orbit"])
        advance(self.state, 60)
        self.assertNotIn("2", self.state["objects"])

    def test_sale_price_drops_with_age_and_use_and_buyer_takes_control(self):
        add_reference_objects(self.state)
        self.assertEqual(resale_price(50_000, 0, 0), 50_000)
        self.assertEqual(resale_price(50_000, 90 * 86400, 0), 25_000)
        self.assertEqual(resale_price(50_000, 0, 168 * 3600), 25_000)
        self.assertEqual(resale_price(50_000, 1e9, 0), 5_000)
        self.bankrupt()
        founded = self.refound()
        with self.assertRaisesRegex(AgencyError, "venta"):
            action(self.state, "buy", {"id": "atlas"})
        sale = valuation(self.state, self.state["objects"]["2"])
        self.assertEqual(sale["used"], self.player["closed_at"] - 780)
        founded["balance"] = sale["price"] - 1
        with self.assertRaisesRegex(AgencyError, "Fondos"):
            action(self.state, "buy", {"id": "2"})
        founded["balance"] = 250_000
        action(self.state, "buy", {"id": "2"})
        self.assertEqual(founded["balance"], 250_000 - sale["price"])
        with self.assertRaisesRegex(AgencyError, "venta"):
            action(self.state, "buy", {"id": "2"})
        action(self.state, "deorbit", {"id": "2"})
        advance(self.state, 1800)
        self.assertNotIn("2", self.state["objects"])

    def test_bots_buy_abandoned_objects_and_can_go_bankrupt_without_stopping_the_player(self):
        self.bankrupt()
        self.refound()
        advance(self.state, 7200)
        self.assertEqual(self.state["objects"]["2"]["owner"], "aurora")
        self.state["agencies"]["aurora"]["balance"] = -1
        advance(self.state, 7200)
        self.assertEqual(self.state["agencies"]["aurora"]["closed_reason"], "quiebra")
        self.assertNotIn("closed_at", self.state["agencies"][self.state["player"]])


class DecisionTests(unittest.TestCase):
    def test_prompt_states_rival_timing_and_groups_equivalent_plans(self):
        prompts = {}

        def capture(actor, scope, context, options, default):
            prompts[actor] = decision_prompt(context, options)
            return "esperar", "modelo de prueba"

        state = initial_state()
        action(state, "design", {
            "nombre": "Alfa", "propulsor": "electron-s1", "etapa": "electron-s2", "carga": "capstone",
        })
        action(state, "contract", {"contrato": "microgravedad"})
        advance(state, 7000, decide=capture)
        action(state, "manufacture", {"id": "1"})
        action(state, "launch", plan(objetivo="suborbital", contrato="microgravedad"))
        advance(state, 200, decide=capture)
        self.assertIn("terminará 5 min antes que este vuelo", prompts["aurora"])
        self.assertIn("Si no cobra: -36 683 §", prompts["aurora"])
        advance(state, 3600, decide=capture)
        self.assertIn("ninguno con vuelo programado", prompts["meridiano"])
        self.assertEqual(prompts["meridiano"].count("Si cobra"), 1)
        self.assertIn("volar_420_90", prompts["meridiano"])

    def test_utility_personalities_and_stable_selection(self):
        base = dict(affordable=True, reserve=30_000, rival_ahead=False, net_if_won=50_000,
                    encuentros_previstos=0, deadline=36000, seconds=3600, espera_zona=0, margen=5)
        options = {"rapido": base, "robusto": {**base, "margen": 30, "seconds": 7200, "espera_zona": 3600}}
        self.assertEqual(choose_by_utility("aurora", 0, options), "rapido")
        self.assertEqual(choose_by_utility("meridiano", 0, options), "robusto")
        self.assertEqual(choose_by_utility("meridiano", 0, dict(reversed(list(options.items())))), "robusto")
        self.assertEqual(choose_by_utility("zenit", 0, {"b": base, "a": base}), "a")

    def test_utility_rejects_risks_and_unviable_contracts(self):
        base = dict(affordable=True, reserve=30_000, rival_ahead=False, net_if_won=50_000,
                    encuentros_previstos=0, deadline=36000, seconds=3600, espera_zona=0, margen=5)
        for change in ({"rival_ahead": True}, {"deadline": 100}, {"encuentros_previstos": 1},
                       {"reserve": 500}, {"net_if_won": 0}, {"affordable": False}):
            with self.subTest(change=change):
                self.assertEqual(choose_by_utility("zenit", 0, {"volar": {**base, **change}}), "esperar")


class ConsoleTests(unittest.TestCase):
    def test_control_reports_the_end_of_bot_competition_without_stopping_the_clock(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "game.sqlite3"
            with game(path, write=True) as state:
                found_agency(state, {"nombre": "Pruebas", "emblema": "orbit", "color": "blue"})
                for company in state["agencies"].values():
                    if company["controller"] == "bot":
                        company["balance"] = -1
                advance(state, 60)
                self.assertEqual(state["time"], 60)
                self.assertEqual(state["player"], "horizonte")
            with patch.dict(app.config, GAME_DATABASE=path):
                page = app.test_client().get("/agencia/control").get_data(as_text=True)
                self.assertIn("No quedan agencias bot operativas", page)

    def test_planner_preview_save_and_cancel_flow(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "game.sqlite3"
            with game(path, write=True) as state:
                self.assertEqual(len(state["agencies"]) - 1, 3)
                found_agency(state, {"nombre": "Pruebas", "emblema": "orbit", "color": "blue"})
                action(state, "design", {
                    "nombre": "Alfa", "propulsor": "electron-s1", "etapa": "electron-s2", "carga": "capstone",
                })
            with patch.dict(app.config, {"GAME_DATABASE": path, "BOT_DECISIONS": None, "TESTING": True}):
                client = app.test_client()
                page = client.get("/agencia/plan").get_data(as_text=True)
                fields = {
                    **plan(zona="cabo"), "csrf": re.search(r'name="csrf" value="([^"]+)"', page)[1],
                    "seccion": "plan", "agencia_en_control": "horizonte",
                }
                self.assertIn("Previsión de órbita en directo", page)
                preview = client.post("/prevision-orbital", data=fields).json
                self.assertEqual(preview["site"]["name"], "Cabo Cañaveral")
                changed = client.post("/prevision-orbital", data={**fields, "altitud": 500}).json
                self.assertGreater(changed["orbit"]["period"], preview["orbit"]["period"])
                response = client.post("/orden/preview", data=fields)
                self.assertIn("Evaluación", response.get_data(as_text=True))
                with game(path) as state:
                    self.assertFalse(state["plans"] or state["missions"])
                page = client.post("/orden/save_plan", data=fields, follow_redirects=True)
                self.assertEqual(page.request.path, "/agencia/control")
                self.assertIn("Misión Alfa · Pendiente", page.get_data(as_text=True))
                with game(path) as state:
                    key, = state["plans"]
                    self.assertFalse(state["missions"])
                response = client.post("/orden/cancel_plan", follow_redirects=True, data={
                    **fields, "seccion": "control", "id": key, "motivo": "otros", "detalle": "Revisión manual",
                })
                self.assertIn("Otros: Revisión manual", response.get_data(as_text=True))

    def test_foundation_persists_utc_and_old_saves_keep_their_elapsed_time(self):
        created = datetime(2026, 9, 2, 14, 30, tzinfo=timezone.utc)
        with TemporaryDirectory() as folder, patch.dict(
            app.config, {"GAME_DATABASE": Path(folder) / "utc.sqlite3"}
        ), patch("service.sim_date.datetime") as clock:
            clock.now.return_value = created
            client = app.test_client()
            welcome = client.get("/fundar").get_data(as_text=True)
            csrf = re.search(r'name="csrf" value="([^"]+)"', welcome)[1]
            self.assertEqual(client.post("/fundar", data={
                "csrf": csrf, "nombre": "UTC", "emblema": "orbit", "color": "turquoise",
            }).status_code, 303)
            clock.now.return_value = datetime(2027, 1, 1, tzinfo=timezone.utc)
            with game(app.config["GAME_DATABASE"]) as state:
                self.assertEqual(simulated_date(state), created)
                state.pop("utc_start")
                state["time"] = 3600
                self.assertEqual(simulated_date(upgrade_state(state)), CELESTIAL_EPOCH.replace(hour=1))

    def test_planner_tracks_current_orbits_with_agency_and_clock(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "orbital.sqlite3"
            own_orbit = Orbit(460, 33, 25, 17, 0)
            rival_orbit = Orbit(680, 60, 10, 90, 0)
            with game(path, write=True) as state:
                del state["needs_foundation"]
                state.update(wall=100, warp=100, utc_start=0)
                add_reference_objects(state)
                for key, orbit, owner in (("own", own_orbit, state["player"]), ("rival", rival_orbit, "aurora")):
                    state["objects"][key] = {
                        "name": f"Objeto {key}", "owner": owner, "orbit": vars(orbit), "mission": None, "remove": None,
                    }
            with patch.dict(app.config, {"GAME_DATABASE": path, "BOT_DECISIONS": None}), patch("app.time", return_value=101):
                client = app.test_client()
                page = client.get("/agencia/plan").get_data(as_text=True)
                self.assertIn("Visor orbital en directo", page)
                self.assertIn("Objeto rival · Aurora Orbital", page)
                csrf = re.search(r'name="agency-token" content="([^"]+)"', page)[1]
                headers = {"X-Agency-Token": csrf, "X-Agency-Context": "horizonte"}
                tick = client.post("/reloj?seccion=plan", headers=headers).json["orbit_view"]
                self.assertEqual((tick["time"], tick["warp"]), (100, 100))
                self.assertEqual(tick["utc"], "2026-01-01T00:01:40+00:00")
                bodies = {body["id"]: body for body in tick["bodies"]}
                self.assertEqual(bodies["301"]["parent"], "Earth")
                self.assertEqual(bodies["606"]["parent"], "Saturn")
                self.assertEqual(bodies["Eris"]["parent"], "Sun")
                initial = client.get("/agencia/plan").get_data(as_text=True)
                self.assertIn('Lunas · Saturno', initial)
                objects = {obj["id"]: obj for obj in tick["objects"]}
                self.assertEqual((objects["own"]["group"], objects["own"]["agency"]), ("own", "Agencia Horizonte"))
                self.assertEqual((objects["rival"]["group"], objects["rival"]["agency"]), ("rival", "Aurora Orbital"))
                self.assertEqual((objects["vela"]["group"], objects["vela"]["kind"]), ("external", "Residuo orbital"))
                for x, y in zip(objects["own"]["position"], own_orbit.position(100)):
                    self.assertAlmostEqual(x, y)
                self.assertNotIn("orbit_view", client.post("/reloj?seccion=control", headers=headers).json)

    def test_workbench_validates_and_saves_current_parts_without_an_upper_stage(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "existing.sqlite3"
            with game(path, write=True) as state:
                del state["needs_foundation"]
                state["agencies"][state["player"]]["designs"]["old"] = {
                    "name": "Prototipo anterior", "core": "ligero", "upper": "estandar", "payload": "sonda",
                }
            with patch.dict(app.config, {"GAME_DATABASE": path, "TESTING": True}):
                client = app.test_client()
                page = client.get("/agencia/vehiculos").get_data(as_text=True)
                self.assertIn("Previsualización del vehículo", page)
                self.assertIn("Prototipo anterior", page)
                self.assertIn("Catálogo retirado", page)
                self.assertIn("data-launcher-limits", page)
                self.assertNotIn('name="carga"', page)
                csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
                fields = {
                    "csrf": csrf, "seccion": "vehiculos", "nombre": "Nuevo Vega", "agencia_en_control": "horizonte",
                    "propulsor": "vega-p80", "etapa": "ninguna", "carga": "ixpe",
                }
                invalid = client.post("/orden/design", data={**fields, "propulsor": "ligero"})
                self.assertEqual(invalid.status_code, 400)
                self.assertIn("Nuevo Vega", invalid.get_data(as_text=True))
                self.assertNotIn("Prototipo anterior", client.get("/agencia/plan").get_data(as_text=True))
                self.assertEqual(client.post("/orden/design", data=fields).status_code, 303)
                self.assertIn("Nuevo Vega", client.get("/agencia/plan").get_data(as_text=True))
            with game(path, write=True) as state:
                design = state["agencies"][state["player"]]["designs"]["1"]
                self.assertEqual(design, {"name": "Nuevo Vega", "core": "vega-p80", "upper": "ninguna"})
                payload = action(state, "buy_payload", {"id": "telemetry_probe"})
                report = flight_plan(state, plan(objetivo="suborbital", payload_unit=payload), preview=True)
                self.assertEqual((report["cost"], report["margin"]), (45_500, 51.4))

    def test_foundation_validates_and_persists_identity_without_overwriting_a_save(self):
        with TemporaryDirectory() as folder, patch.dict(
            app.config, {"GAME_DATABASE": Path(folder) / "test.sqlite3", "TESTING": True}
        ):
            client = app.test_client()
            welcome = client.get("/", follow_redirects=True)
            self.assertEqual(welcome.request.path, "/fundar")
            start = welcome.get_data(as_text=True)
            self.assertEqual(re.findall(r'<a [^>]*href="([^"]+)"', start), ["#content"])
            self.assertEqual(start.count('type="radio" name="emblema"'), 12)
            self.assertIn("Gratis", start)
            for path in ("/catalogo", "/?category=cargas-utiles", "/agencia/plan"):
                self.assertEqual(client.get(path).location, "/fundar")
            csrf = re.search(r'name="csrf" value="([^"]+)"', welcome.get_data(as_text=True))[1]
            fields = {
                "csrf": csrf, "nombre": "Órbita Sur", "emblema": "satellite",
                "color": "violet", "sede": "Cádiz", "lema": "Más allá",
            }
            self.assertEqual(client.post("/fundar").status_code, 403)
            self.assertEqual(client.post("/reloj?seccion=control", headers={"X-Agency-Token": csrf}).status_code, 409)
            self.assertEqual(client.post("/orden/warp", data={"csrf": csrf, "ritmo": "1000"}).status_code, 409)
            invalid = client.post("/fundar", data={**fields, "emblema": "otro"})
            self.assertEqual(invalid.status_code, 400)
            self.assertIn("Órbita Sur", invalid.get_data(as_text=True))
            self.assertEqual(client.get("/").location, "/fundar")

            established = client.post("/fundar", data=fields, follow_redirects=True).get_data(as_text=True)
            for text in ("Órbita Sur", "Cádiz", "Más allá", "palette-violet", "mission-icons.svg#satellite"):
                self.assertIn(text, established)
            reopened = app.test_client().get("/").get_data(as_text=True)
            self.assertIn("Órbita Sur", reopened)

    def test_foundation_and_switch_keep_agencies_operational_and_separate(self):
        def alfa_group(client):
            html = client.get("/agencia/plan").get_data(as_text=True)
            data = re.search(r'id="orbital-snapshot"[^>]*>(.*?)</script>', html)[1]
            return next(obj["group"] for obj in json.loads(data)["objects"] if obj["id"] == "2")

        with TemporaryDirectory() as folder:
            path = Path(folder) / "existing.sqlite3"
            with game(path, write=True) as state:
                del state["needs_foundation"]
                action(state, "design", {
                    "nombre": "Diseño original", "propulsor": "electron-s1", "etapa": "electron-s2", "carga": "capstone",
                })
                action(state, "contract", {"contrato": "observacion"})
                action(state, "manufacture", {"id": "1"})
                action(state, "launch", plan(contrato="observacion"))
                advance(state, 780)
                state["agencies"]["horizonte"]["balance"] = 800_000
            with patch.dict(app.config, {"GAME_DATABASE": path, "BOT_DECISIONS": None, "TESTING": True}):
                client = app.test_client()
                page = client.get("/agencia/agencia").get_data(as_text=True)
                self.assertIn('href="/fundar"', page)
                self.assertIn("Cargo total a Agencia Horizonte", client.get("/fundar").get_data(as_text=True))
                csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
                old_context = {"csrf": csrf, "agencia_en_control": "horizonte"}
                fields = {**old_context, "nombre": "Nueva", "emblema": "star", "color": "blue"}
                self.assertEqual(client.post("/fundar", data=fields).location, "/agencia/control")
                with game(path) as state:
                    founded = state["player"]
                    self.assertNotEqual(founded, "horizonte")
                    self.assertEqual(state["agencies"][founded]["balance"], 250_000)
                    self.assertEqual(state["agencies"]["horizonte"]["balance"], 300_000)
                    self.assertNotIn("closed_at", state["agencies"]["horizonte"])
                    self.assertEqual(state["missions"]["2"]["status"], "orbit")
                    self.assertEqual(state["objects"]["2"]["owner"], "horizonte")
                self.assertNotIn("Diseño original", client.get("/agencia/vehiculos").get_data(as_text=True))
                self.assertNotIn("Retirar Misión Alfa", client.get("/agencia/orbita").get_data(as_text=True))
                self.assertEqual(alfa_group(client), "rival")
                stale = client.post("/orden/rename", data={**old_context, "nombre": "Obsoleta"}, follow_redirects=True)
                self.assertIn("La orden no se aplicó", stale.get_data(as_text=True))
                headers = {"X-Agency-Token": csrf, "X-Agency-Context": "horizonte"}
                self.assertEqual(client.post("/reloj?seccion=control", headers=headers).status_code, 409)
                self.assertEqual(client.post("/fundar", data=fields).location, "/fundar")
                context = {"csrf": csrf, "agencia_en_control": founded}
                rejected = client.post("/fundar", data={
                    **context, "nombre": "Sin fondos", "emblema": "star", "color": "blue",
                })
                self.assertEqual(rejected.status_code, 400)
                self.assertIn("Fondos insuficientes", rejected.get_data(as_text=True))
                client.post("/orden/contract", data={**context, "contrato": "observacion"})
                invalid = client.post("/agencia/cambiar", data={**context, "destino": "aurora"}, follow_redirects=True)
                self.assertIn("Selecciona una agencia operativa", invalid.get_data(as_text=True))
                self.assertEqual(client.post("/agencia/cambiar", data={**context, "destino": "horizonte"}).status_code, 303)
                self.assertIn("Diseño original", client.get("/agencia/vehiculos").get_data(as_text=True))
                self.assertIn("Retirar Misión Alfa", client.get("/agencia/orbita").get_data(as_text=True))
                self.assertEqual(alfa_group(client), "own")
            with game(path) as state:
                self.assertEqual(state["player"], "horizonte")
                self.assertEqual(set(state["contracts"]["observacion"]["entries"]), {"horizonte", founded})
                self.assertEqual(state["agencies"][founded]["name"], "Nueva")
                self.assertEqual(len(state["agencies"]), 5)

    def test_active_bankruptcy_falls_back_to_another_owned_agency(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "portfolio.sqlite3"
            with game(path, write=True) as state:
                del state["needs_foundation"]
                state["agencies"]["horizonte"]["balance"] = 800_000
                found_agency(state, {"nombre": "Nueva", "emblema": "star", "color": "blue"})
                founded = state["player"]
                state["agencies"][founded]["balance"] = 0
                state.update(wall=100, warp=1000)
            with patch.dict(app.config, {"GAME_DATABASE": path, "BOT_DECISIONS": None}), patch("app.time", return_value=101):
                client = app.test_client()
                page = client.get("/agencia/control").get_data(as_text=True)
                csrf = re.search(r'name="agency-token" content="([^"]+)"', page)[1]
                result = client.post("/reloj?seccion=control", headers={"X-Agency-Token": csrf, "X-Agency-Context": founded})
                self.assertEqual(result.status_code, 409)
                page = client.get("/agencia/agencia").get_data(as_text=True)
                self.assertIn("Tu agencia quebró", page)
                self.assertIn("Inoperativa · quiebra", page)
                self.assertNotIn("Dirigir Nueva", page)
            with game(path) as state:
                self.assertEqual((state["player"], state["warp"]), ("horizonte", 0))
                self.assertEqual(state["time"], state["agencies"][founded]["closed_at"])
                self.assertGreater(state["agencies"]["horizonte"]["balance"], 0)

    def test_new_agency_cannot_reuse_the_name_of_the_bankrupt_one(self):
        state = initial_state()
        state["agencies"]["horizonte"].update(name="Antigua", balance=-1)
        advance(state, 60)
        with self.assertRaisesRegex(AgencyError, "Ya existe"):
            found_agency(state, {"nombre": "antigua", "emblema": "star", "color": "blue"})
        self.assertEqual(state["player"], "horizonte")

    def test_bankruptcy_during_a_tick_is_saved_and_only_allows_a_new_foundation(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "bankrupt.sqlite3"
            with game(path, write=True) as state:
                del state["needs_foundation"]
                state["agencies"]["horizonte"].update(name="Antigua", balance=100)
                action(state, "design", {
                    "nombre": "Alfa", "propulsor": "electron-s1", "etapa": "electron-s2", "carga": "capstone",
                })
                state["agencies"]["horizonte"]["balance"] = 50_300
                action(state, "manufacture", {"id": "1"})
                action(state, "launch", plan(horas="1"))
                advance(state, 800)
                state.update(wall=100, warp=1000)
            with patch.dict(app.config, {
                "GAME_DATABASE": path, "BOT_DECISIONS": None, "TESTING": True,
            }), patch("app.time", return_value=101):
                client = app.test_client()
                page = client.get("/agencia/control").get_data(as_text=True)
                self.assertIn("Riesgo de quiebra", page)
                csrf = re.search(r'name="agency-token" content="([^"]+)"', page)[1]
                tick = client.post("/reloj?seccion=control", headers={"X-Agency-Token": csrf, "X-Agency-Context": "horizonte"})
                self.assertEqual(tick.status_code, 409)
                for page_url in ("/agencia/control", "/catalogo"):
                    self.assertEqual(client.get(page_url).location, "/fundar")
                self.assertIn("Antigua", client.get("/fundar").get_data(as_text=True))
                fields = {"csrf": csrf, "nombre": "Nueva", "emblema": "comet", "color": "gold"}
                self.assertEqual(client.post("/fundar", data=fields).status_code, 303)
                registry = client.get("/agencia/orbita").get_data(as_text=True)
                self.assertIn("Comprar Misión Alfa", registry)
                viewer = client.get("/agencia/plan").get_data(as_text=True)
                self.assertIn('"group": "inactive"', viewer)
                context = re.search(r'name="agencia_en_control" value="([^"]+)"', viewer)[1]
                self.assertEqual(client.post("/orden/buy", data={
                    "csrf": csrf, "seccion": "orbita", "id": "2", "agencia_en_control": context,
                }).status_code, 303)
                self.assertIn("Retirar Misión Alfa", client.get("/agencia/orbita").get_data(as_text=True))
                self.assertIn("Inoperativa desde", client.get("/agencia/acuerdos").get_data(as_text=True))

    def test_identity_editor_preserves_existing_progress(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "existing.sqlite3"
            with game(path, write=True) as state:
                # Simula un guardado anterior a la fundación y a los emblemas.
                del state["needs_foundation"]
                player = state["agencies"][state["player"]]
                del player["identity"]
                player["balance"] = 123456
                state["time"] = 3600
                action(state, "contract", {"contrato": "microgravedad"})
            with patch.dict(app.config, {"GAME_DATABASE": path, "TESTING": True}):
                client = app.test_client()
                page = client.get("/agencia/agencia")
                self.assertEqual(page.status_code, 200)
                self.assertIn("palette-turquoise", page.get_data(as_text=True))
                csrf = re.search(r'name="csrf" value="([^"]+)"', page.get_data(as_text=True))[1]
                fields = {
                    "csrf": csrf, "seccion": "agencia", "nombre": "Alfa", "color": "gold", "agencia_en_control": "horizonte",
                    "emblema": "rocket", "sede": "Vigo", "lema": "Explorar",
                }
                self.assertEqual(client.post("/orden/identity", data={**fields, "lema": "x" * 101}).status_code, 400)
                self.assertEqual(client.post("/orden/identity", data=fields).status_code, 303)
            with game(path) as state:
                player = state["agencies"][state["player"]]
                self.assertEqual(player["identity"], {"color": "gold", "emblema": "rocket", "sede": "Vigo", "lema": "Explorar"})
                self.assertEqual(player["balance"], 123456)
                self.assertEqual(state["time"], 3600)
                self.assertIn("microgravedad", state["contracts"])

    def test_console_actions_and_clock_persist_in_a_new_client(self):
        with TemporaryDirectory() as folder, patch.dict(
            app.config, {"GAME_DATABASE": Path(folder) / "test.sqlite3", "TESTING": True}
        ), patch("app.time", side_effect=[100, 100, 101]):
            client = app.test_client()
            self.assertEqual(client.post("/orden/rename").status_code, 403)
            welcome = client.get("/", follow_redirects=True).get_data(as_text=True)
            csrf = re.search(r'name="csrf" value="([^"]+)"', welcome)[1]
            page = client.post("/fundar", data={
                "csrf": csrf, "nombre": "Horizonte", "emblema": "orbit", "color": "turquoise",
            }, follow_redirects=True).get_data(as_text=True)
            self.assertIn("Control de misión", page)
            csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
            fields = {"csrf": csrf, "seccion": "agencia", "agencia_en_control": "horizonte"}
            self.assertEqual(client.post("/orden/rename", data={**fields, "nombre": "Alfa"}).status_code, 303)
            self.assertEqual(client.post("/orden/warp", data={**fields, "ritmo": "1000"}).status_code, 303)
            tick = client.post("/reloj?seccion=orbita", headers={"X-Agency-Token": csrf, "X-Agency-Context": "horizonte"})
            self.assertEqual(tick.status_code, 200)
            self.assertIn("00:16:40", tick.json["clock"])
            self.assertIn("No se rastrean objetos", tick.json["telemetry"])
            reopened = app.test_client()
            for section in ("control", "plan", "vehiculos", "personal", "agencia", "acuerdos", "orbita", "missions", "market", "map"):
                page = reopened.get(f"/agencia/{section}")
                self.assertEqual(page.status_code, 200)
                self.assertIn("Alfa", page.get_data(as_text=True))
            self.assertIn("Aurora Orbital", reopened.get("/agencia/acuerdos").get_data(as_text=True))
