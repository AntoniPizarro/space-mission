from dataclasses import asdict
from itertools import combinations
from math import floor, isfinite

import config
from service.bot_decisions import choose_by_utility
from service.calculations import (
    contract_reward, flight_budget, operating_cost, orbital_encounter, resale_price, seconds_until_insolvent,
)
from service.flight_profiles import AU_KM, DESTINATIONS, SOLAR_MU, TARGETS, travel_profile
from service.orbits import COLLISION_KM, Orbit, first_approach
from service.parts import CORES, LAUNCHER_SLOTS, NO_UPPER, PAYLOADS, UPPERS, current_design, launcher_limits
from service.payloads import MODULE_SLOTS, PAYLOAD_PRESETS, REQUIRED_SLOTS, catalog_payload, describe_payload
from service.sim_date import new_start

WARPS = (0, 1, 5, 10, 50, 100, 1000, 10000, 100000)
ROLES = {"operaciones": ("Operaciones", 220), "ingenieria": ("Ingeniería", 300)}
PLAYER = "horizonte"
EMBLEMS = {
    "orbit": "Órbita", "rocket": "Cohete", "satellite": "Satélite", "star": "Estrella",
    "planet": "Planeta", "moon": "Luna", "comet": "Cometa", "astronaut": "Astronauta",
    "antenna": "Antena", "galaxy": "Galaxia", "shield": "Escudo", "constellation": "Constelación",
}
PALETTES = {"turquoise": "Turquesa", "gold": "Dorado", "violet": "Violeta", "blue": "Azul"}
DEFAULT_IDENTITY = {"emblema": "orbit", "color": "turquoise", "sede": "", "lema": ""}
BOT_PROFILES = {
    "aurora": ("Aurora Orbital", "Suborbital y costes bajos", "microgravedad", 2 * 3600),
    "meridiano": ("Meridiano Espacial", "Observación orbital", "observacion", 3 * 3600),
    "zenit": ("Zenit Espacial", "Observación y competencia orbital", "observacion", 4 * 3600),
}
BOT_SITES = {"aurora": "mahia", "meridiano": "kourou", "zenit": "vandenberg"}
LAUNCH_SITES = config.LAUNCH_SITES
PLAN_FIELDS = ("nombre", "vehiculo", "payload_unit", "objetivo", "zona", "espera", "contrato", "destination",
               "altitud", "inclinacion", "nodo", "fase", "horas")
PLAN_STATUS = {"pending": "Pendiente", "scheduled": "Programada", "launched": "Lanzada", "cancelled": "Cancelada"}
CANCEL_REASONS = {"tecnico": "Problema técnico", "meteorologia": "Meteorología",
                  "presupuesto": "Presupuesto", "prioridades": "Cambio de prioridades", "otros": "Otros"}
BOT_PURCHASE_RESERVE = 150_000
BOT_MARKET_RESERVE = 250_000
CONTRACTS = {
    "microgravedad": ("Ensayo de microgravedad", "suborbital", 72_000, 12 * 3600),
    "observacion": ("Carrera de observación", "orbital", 155_000, 30 * 3600),
    "earth_mapping": ("Cartografía terrestre", "orbital", 110_000, 36 * 3600),
    "relay": ("Puesta en servicio de un enlace", "orbital", 90_000, 36 * 3600),
    "resilience": ("Prueba de enlace de emergencia", "orbital", 85_000, 36 * 3600),
    "lunar_probe": ("Datos de la superficie lunar", "surface", 480_000, 14 * 86400),
    "solar_research": ("Investigación heliocéntrica", "escape", 420_000, 30 * 86400),
    "deep_space": ("Reconocimiento de espacio profundo", "visit", 700_000, 1000 * 86400),
}
MISSION_CATEGORIES = {
    "microgravedad": "Investigación", "observacion": "Investigación", "earth_mapping": "Investigación",
    "relay": "Telecomunicaciones",
    "resilience": "Militar", "lunar_probe": "Investigación", "solar_research": "Investigación",
    "deep_space": "Investigación",
}
STATUS = {
    "scheduled": "Programada", "ascent": "Ascenso", "insertion": "Inserción",
    "flight": "Vuelo suborbital", "orbit": "En órbita · operaciones",
    "transfer": "En transferencia", "surface": "Sonda en superficie",
    "completed": "Completada", "failed": "Fallida", "collision": "Colisión",
    "aborted": "Cancelada",
}
FINISHED = {"completed", "failed", "collision", "aborted"}


class AgencyError(ValueError):
    pass


def new_agency(label, controller):
    return {
        "name": label, "controller": controller, "balance": config.STARTING_CAPITAL,
        "upkeep_fraction": 0.0, "staff": {role: 1 for role in ROLES},
        "alliance": "", "designs": {}, "payload_designs": {}, "wins": 0,
    }


def new_bots(now):
    return {
        key: {**new_agency(label, "bot"), "next_turn": now + interval}
        for key, (label, _, _, interval) in BOT_PROFILES.items()
    }


def initial_state():
    return {
        "time": 0.0, "utc_start": new_start(), "wall": None, "warp": 0, "next_id": 1,
        "agencies": {
            PLAYER: {**new_agency("Agencia Horizonte", "human"), "identity": DEFAULT_IDENTITY.copy()},
            **new_bots(0),
        },
        "player": PLAYER, "offers": {}, "contracts": {}, "plans": {}, "missions": {}, "events": [],
        "objects": {}, "probes": {}, "vehicles": {}, "next_vehicle_id": 1,
        "payload_units": {}, "next_payload_id": 1,
    }


def upgrade_state(state):
    state.setdefault("utc_start", 0)
    state.setdefault("plans", {})
    state.setdefault("vehicles", {})
    state.setdefault("probes", {})
    state.setdefault("next_vehicle_id", 1)
    state.setdefault("payload_units", {})
    state.setdefault("next_payload_id", 1)
    if "vela" in state["objects"]:
        state["objects"]["vela"].setdefault("kind", "Residuo orbital")
    if "agencies" in state:
        for key, bot in new_bots(state["time"]).items():
            state["agencies"].setdefault(key, bot)
        for company in state["agencies"].values():
            company.setdefault("payload_designs", {})
        for agency in owned_agencies(state).values():
            agency.setdefault("identity", DEFAULT_IDENTITY.copy())
        return state
    player = new_agency(state.pop("name"), "human")
    player["identity"] = DEFAULT_IDENTITY.copy()
    for key in ("balance", "upkeep_fraction", "staff", "alliance", "designs"):
        player[key] = state.pop(key)
    state["player"] = PLAYER
    state["agencies"] = {PLAYER: player, **new_bots(state["time"])}
    if player["alliance"] in state["agencies"]:
        state["agencies"][player["alliance"]]["alliance"] = PLAYER
    state["offers"] = {}
    for mission in state["missions"].values():
        mission["owner"] = PLAYER
    for obj in state["objects"].values():
        obj["owner"] = PLAYER if obj["mission"] is not None else None
    for race in state["contracts"].values():
        status = race["state"]
        race.update(
            state={"won": "won", "lost": "expired"}.get(status, "open"),
            entries={PLAYER: status}, winner=PLAYER if status == "won" else None,
            reopen=state["time"] if status in {"won", "lost"} else None,
        )
        player["wins"] += status == "won"
    return state


def console_state(state):
    player = state["player"]
    return {**state, **state["agencies"][player]}


def is_closed(agency):
    return agency.get("closed_at") is not None


def has_active_bots(state):
    return any(agency["controller"] == "bot" and not is_closed(agency)
               for agency in state["agencies"].values())


def owned_agencies(state):
    if state.get("needs_foundation"):
        return {}
    return {key: agency for key, agency in state["agencies"].items() if agency["controller"] == "human"}


def must_found(state):
    return bool(state.get("needs_foundation")) or is_closed(state["agencies"][state["player"]])


def switch_agency(state, target):
    agency = owned_agencies(state).get(target)
    if agency is None or is_closed(agency):
        raise AgencyError("Selecciona una agencia operativa de tu cartera.")
    if target != state["player"]:
        state.update(player=target, warp=0, wall=None)


def runway(agency):
    return seconds_until_insolvent(agency["balance"], agency["upkeep_fraction"], upkeep(agency))


def foundation_terms(state):
    first = state.get("needs_foundation")
    current = state["agencies"][state["player"]]
    cost = 0 if first else config.FOUNDING_COST
    sponsor_id = "" if first or is_closed(current) else state["player"]
    return {
        "previous": current if not first and not sponsor_id else None,
        "sponsor_id": sponsor_id, "sponsor": current if sponsor_id else None,
        "cost": cost, "capital": config.STARTING_CAPITAL - cost,
        "debit": config.STARTING_CAPITAL if sponsor_id else 0,
    }


def money(amount):
    return f"{amount:,}".replace(",", " ") + " §"


def found_agency(state, form):
    terms = foundation_terms(state)
    label = name(form)
    if any(label.casefold() == agency["name"].casefold() for key, agency in state["agencies"].items()
           if not state.get("needs_foundation") or key != state["player"]):
        raise AgencyError("Ya existe una agencia con ese nombre.")
    founded = new_agency(label, "human")
    update_identity(founded, form)
    founded["balance"] = terms["capital"]
    if terms["sponsor"] is not None:
        spend(terms["sponsor"], terms["debit"])
    if not state.get("needs_foundation"):
        state["player"] = f"agencia-{identifier(state)}"
    state["agencies"][state["player"]] = founded
    state.pop("needs_foundation", None)
    state.update(warp=0, wall=None)
    log(state, f"Fundación de {label}. Capital disponible: {money(terms['capital'])}.")


def close_agency(state, actor, reason):
    agency = state["agencies"][actor]
    for mission in state["missions"].values():
        if mission["owner"] == actor and mission["status"] not in FINISHED:
            end_mission(state, mission, "aborted", f"Operaciones interrumpidas: {reason} de {agency['name']}.")
    for plan in state["plans"].values():
        if plan["owner"] == actor and plan["status"] == "pending":
            plan.update(status="cancelled", reason=f"Agencia inoperativa por {reason}.")
    for contract in state["contracts"].values():
        if contract["state"] == "open":
            contract["entries"].pop(actor, None)
    if agency["alliance"]:
        state["agencies"][agency["alliance"]]["alliance"] = agency["alliance"] = ""
    state["offers"] = {recipient: sender for recipient, sender in state["offers"].items()
                       if actor not in (recipient, sender)}
    agency.update(balance=0, upkeep_fraction=0.0, closed_at=state["time"], closed_reason=reason)
    log(state, f"{agency['name']} queda inoperativa por {reason}. Sus objetos en órbita salen a la venta.")


def for_sale(state, obj):
    owner = state["agencies"].get(obj.get("owner"))
    return bool(owner and is_closed(owner) and obj["remove"] is None and obj["mission"] is not None)


def valuation(state, obj):
    mission = state["missions"][obj["mission"]]
    start = obj["orbit"]["epoch"]
    stopped = min(mission["end"], mission.get("ended", mission["end"]), state["time"])
    age, used = max(0, state["time"] - start), max(0, stopped - start)
    return {"cost": mission["cost"], "age": age, "used": used, "price": resale_price(mission["cost"], age, used)}


def flight_designs(agency):
    return {key: design for key, design in agency["designs"].items() if current_design(design)}


def active_missions(state, actor):
    return sum(m["owner"] == actor and m["status"] not in FINISHED for m in state["missions"].values())


def propose_alliance(state, actor, partner):
    agencies = state["agencies"]
    if partner not in agencies or partner == actor:
        raise AgencyError("Selecciona otra agencia.")
    if is_closed(agencies[partner]):
        raise AgencyError("Esa agencia está inoperativa.")
    if agencies[actor]["alliance"] or agencies[partner]["alliance"]:
        raise AgencyError("Una de las agencias ya tiene una alianza.")
    if actor in state["offers"] or any(sender == actor for sender in state["offers"].values()):
        raise AgencyError("Ya tienes una propuesta pendiente.")
    if partner in state["offers"] or any(sender == partner for sender in state["offers"].values()):
        raise AgencyError("La otra agencia ya tiene una propuesta pendiente.")
    if agencies[actor]["balance"] < 10_000:
        raise AgencyError("Fondos insuficientes para proponer una alianza.")
    state["offers"][partner] = actor
    log(state, f"{agencies[actor]['name']} propuso una alianza a {agencies[partner]['name']}.")


def reply_alliance(state, actor, accepted):
    sender = state["offers"].get(actor)
    if sender is None:
        raise AgencyError("No hay una propuesta pendiente.")
    agencies = state["agencies"]
    sender_agency, recipient = agencies[sender], agencies[actor]
    if accepted:
        if sender_agency["alliance"] or recipient["alliance"] or sender_agency["balance"] < 10_000:
            log(state, f"Propuesta entre {sender_agency['name']} y {recipient['name']} caducada: ya no cumple las condiciones.")
        else:
            spend(sender_agency, 10_000)
            sender_agency["alliance"], recipient["alliance"] = actor, sender
            log(state, f"Alianza firmada: {sender_agency['name']} y {recipient['name']}.")
    else:
        log(state, f"{recipient['name']} rechazó la oferta de {sender_agency['name']}.")
    del state["offers"][actor]


def upkeep(state):
    return 125 + sum(ROLES[role][1] * count for role, count in state["staff"].items())


def log(state, text):
    state["events"].insert(0, {"time": state["time"], "text": text})
    del state["events"][60:]


def required(state, group, key, message):
    if key not in state[group]:
        raise AgencyError(message)
    return state[group][key]


def choice(form, key, options):
    value = form.get(key, "")
    if value not in options:
        raise AgencyError(f"Selecciona un valor válido para {key}.")
    return value


def number(form, key, minimum, maximum, parse=float):
    try:
        value = parse(form.get(key, ""))
    except ValueError:
        raise AgencyError(f"Introduce un número válido para {key}.") from None
    if not isfinite(value) or not minimum <= value <= maximum:
        raise AgencyError(f"{key}: debe estar entre {minimum} y {maximum}.")
    return value


def name(form):
    text = form.get("nombre", "").strip()
    if not 1 <= len(text) <= 48:
        raise AgencyError("Introduce un nombre de entre 1 y 48 caracteres.")
    return text


def update_identity(agency, form):
    label = name(form)
    identity = {"emblema": choice(form, "emblema", EMBLEMS), "color": choice(form, "color", PALETTES)}
    for field, limit in (("sede", 60), ("lema", 100)):
        text = form.get(field, "").strip()
        if len(text) > limit or any(character in text for character in "\r\n"):
            raise AgencyError(f"El campo «{field}» debe tener como máximo {limit} caracteres en una línea.")
        identity[field] = text
    agency.update(name=label, identity=identity)


def spend(state, value):
    if state["balance"] < value:
        raise AgencyError("Fondos insuficientes.")
    state["balance"] -= value


def identifier(state):
    key = str(state["next_id"])
    state["next_id"] += 1
    return key


def design_cost(design):
    packed = PAYLOADS[design["payload"]].cost if "payload" in design else 0
    return packed + sum(parts[design[key]].cost for _, key, _, parts in LAUNCHER_SLOTS
                        if design[key] != NO_UPPER)


def ready_payloads(state, actor):
    return {key: unit for key, unit in state["payload_units"].items()
            if unit["owner"] == actor and not unit["reserved"]}


def payload_order(state, actor, kind, form):
    company = state["agencies"][actor]
    designs = company["payload_designs"]
    if kind == "design_payload":
        if not company["staff"]["ingenieria"]:
            raise AgencyError("Contrata personal de ingeniería para diseñar cargas.")
        components = {slot: choice(form, slot, modules) for slot, (_, modules) in MODULE_SLOTS.items()
                      if slot in REQUIRED_SLOTS or form.get(slot)}
        payload = describe_payload(name(form), components)
        key = identifier(state)
        designs[key] = payload
        log(state, f"{company['name']} · Plano de carga guardado: {designs[key]['name']}.")
        return key
    if kind == "manufacture_payload":
        payload = required(company, "payload_designs", form.get("id"), "Plano de carga desconocido.")
    else:
        payload = catalog_payload(choice(form, "id", PAYLOAD_PRESETS))
    spend(company, payload["cost"])
    key = f"payload-{state['next_payload_id']}"
    state["next_payload_id"] += 1
    state["payload_units"][key] = {"payload": payload, "owner": actor, "reserved": False}
    log(state, f"{company['name']} · Carga adquirida: {payload['name']} por {money(payload['cost'])}.")
    return key


def ready_vehicles(state, actor):
    return {key: unit for key, unit in state["vehicles"].items()
            if unit["owner"] == actor and not unit["reserved"] and unit["price"] is None
            and current_design(unit["design"])}


def market_vehicles(state):
    return {key: {"name": unit["design"]["name"], "owner": unit["owner"], "price": unit["price"],
                  "capacity": flight_performance(unit["design"], False, 0, 0)[0],
                  "orbital": unit["design"]["upper"] != NO_UPPER,
                  "limits": launcher_limits(unit["design"]), "packed": "payload" in unit["design"]}
            for key, unit in state["vehicles"].items()
            if unit["price"] is not None and not is_closed(state["agencies"][unit["owner"]])
            and current_design(unit["design"])}


def vehicle_options(state, actor):
    result = {key: vehicle_option(design) for key, design in
              flight_designs(state["agencies"][actor]).items()}
    for key, unit in ready_vehicles(state, actor).items():
        option = unit["blueprint"] if unit["blueprint"] in result else key
        result.setdefault(option, vehicle_option(unit["design"]))["ready"] += 1
    return result


def vehicle_option(design):
    return {"name": design["name"], "ready": 0, "limits": launcher_limits(design),
            "packed": "payload" in design}


def find_ready_vehicle(state, actor, reference):
    return next(((key, unit) for key, unit in ready_vehicles(state, actor).items()
                 if reference == key or reference == unit["blueprint"]), (None, None))


def manufacture_vehicle(state, actor, blueprint_id):
    company = state["agencies"][actor]
    design = required(company, "designs", blueprint_id, "Diseño desconocido.")
    if not current_design(design):
        raise AgencyError("No se pueden fabricar piezas retiradas.")
    cost = design_cost(design)
    spend(company, cost)
    key = f"vehicle-{state['next_vehicle_id']}"
    state["next_vehicle_id"] += 1
    state["vehicles"][key] = {"design": design.copy(), "owner": actor, "blueprint": blueprint_id,
                             "price": None, "reserved": False, "cost": cost}
    log(state, f"{company['name']} · Unidad adquirida: {design['name']} por {money(cost)}.")
    return key


def vehicle_orders(state, actor, kind, form):
    if kind == "manufacture":
        return manufacture_vehicle(state, actor, form.get("id"))
    key = form.get("id")
    unit = required(state, "vehicles", key, "Unidad desconocida.")
    if unit["reserved"]:
        raise AgencyError("La unidad está reservada para un vuelo.")
    if kind == "buy_vehicle":
        seller = unit["owner"]
        if seller == actor or unit["price"] is None or is_closed(state["agencies"][seller]) or not current_design(unit["design"]):
            raise AgencyError("Esta unidad no está a la venta.")
        price = unit["price"]
        if form.get("seller") != seller or number(form, "price", 1, 10_000_000, int) != price:
            raise AgencyError("La oferta ha cambiado. Revisa el vendedor y el precio antes de volver a comprar.")
        spend(state["agencies"][actor], price)
        state["agencies"][seller]["balance"] += price
        unit.update(owner=actor, price=None, blueprint=None)
        log(state, f"{state['agencies'][actor]['name']} compró {unit['design']['name']} por {money(price)}.")
    elif unit["owner"] != actor:
        raise AgencyError("Solo puedes gestionar unidades de tu agencia.")
    elif kind == "list_vehicle":
        if not current_design(unit["design"]):
            raise AgencyError("La unidad usa piezas retiradas.")
        unit["price"] = number(form, "price", 1, 10_000_000, int)
    else:
        unit["price"] = None


def flight_performance(design, orbital, altitude, inclination, payload=None):
    upper = UPPERS.get(design["upper"])
    capacity = CORES[design["core"]].points + (upper.points if upper else 0)
    load = payload["mass"] / 25 if payload else PAYLOADS[design["payload"]].points if "payload" in design else 0
    demand = load + (
        78 + altitude / 24 + abs(inclination - 28.5) / 8 if orbital else 28
    )
    return capacity, demand


def launch_slot(state, site, requested):
    if site is None:
        return requested  # Vuelos históricos sin zona y escenarios internos.
    cadence = LAUNCH_SITES[site][3] * 3600
    reservations = sorted(
        mission["start"] for mission in state["missions"].values()
        if mission.get("site") == site and (mission["status"] == "scheduled" or "launched_at" in mission)
    )
    for reserved in reservations:
        if abs(requested - reserved) < cadence:
            requested = reserved + cadence
    return requested


def flight_geometry(form, target, epoch):
    if target == "suborbital":
        return None, None, 0, 0
    altitude = number(form, "altitud", 180, 2000, int) if target not in {"escape", "surface"} else 0
    center, travel, delta_v = "Earth", 0, 0
    if target not in {"orbital", "suborbital"}:
        destination = choice(form, "destination", DESTINATIONS) if target in {"visit", "surface"} else None
        center, travel, delta_v = travel_profile(target, altitude, destination)
    if target == "surface":
        return None, center, travel, delta_v
    frame = {}
    if center == "Sun":
        frame = {"body": center, "body_radius": 695700, "mu": SOLAR_MU}
        altitude = AU_KM - frame["body_radius"]
    elif center != "Earth":
        body = DESTINATIONS[center]
        frame = {"body": center, "body_radius": body.radius, "mu": body.mu}
    orbit = Orbit(altitude, number(form, "inclinacion", 0, 180),
                  number(form, "nodo", 0, 360) % 360, number(form, "fase", 0, 360) % 360,
                  epoch + travel, **frame)
    return orbit, center, travel, delta_v


def launch_window(state, form, *, immediate=False):
    delay = number(form, "espera", 0, 1440)
    site = choice(form, "zona", LAUNCH_SITES) if "zona" in form else None
    requested = state["time"] + (0 if immediate else max(delay, 1 if site else 0) * 60)
    return site, requested, launch_slot(state, site, requested)


def flight_plan(state, form, *, actor=None, preview=False, immediate=False):
    actor = actor or state["player"]
    agency = state["agencies"][actor]
    reference = form.get("vehiculo", "")
    vehicle_id, unit = find_ready_vehicle(state, actor, reference)
    design = unit["design"] if unit else required(agency, "designs", reference, "Selecciona un diseño o una unidad disponible.")
    if not current_design(design):
        raise AgencyError("Este diseño usa piezas retiradas. Guarda un diseño nuevo con el catálogo actual.")
    payload_id = form.get("payload_unit", "")
    payload = None
    if "payload" in design:
        if payload_id:
            raise AgencyError("Este lanzador histórico ya incluye una carga fija.")
    elif payload_id.startswith("catalog:") and preview:
        payload = catalog_payload(choice({"id": payload_id.removeprefix("catalog:")}, "id", PAYLOAD_PRESETS))
    else:
        payload = required({"ready": ready_payloads(state, actor)}, "ready", payload_id,
                           "Selecciona una unidad de carga disponible de tu agencia.")["payload"]
    target = choice(form, "objetivo", TARGETS)
    site, requested, start = launch_window(state, form, immediate=immediate)
    if immediate and start != requested:
        raise AgencyError(f"La zona no admite un despegue ahora. Próximo hueco en {(start-requested)/3600:.2f} h.")
    orbital = target != "suborbital"
    hours = number(form, "horas", 1, 168) if orbital else 0
    start_insertion = start + 600
    insertion = start + 780
    orbit, center, travel, delta_v = flight_geometry(form, target, insertion)
    altitude = orbit.altitude if orbit else 0 if target == "surface" else 105
    capacity, demand = flight_performance(design, orbital, min(altitude, 2000) if center == "Earth" else 250,
                                         orbit.inclination if orbit else 0, payload)
    demand += delta_v * 6
    margin = capacity - demand
    failure = None
    if margin < 0:
        failure = "Rendimiento insuficiente para alcanzar el objetivo."
    elif orbital and design["upper"] == NO_UPPER:
        failure = "Falta una etapa de inserción; el vehículo no circularizará."
    elif orbit and center == "Earth" and altitude < 200:
        failure = "Órbita demasiado baja para sostener las operaciones del modelo."
    elif target == "surface" and not (("landing" in payload["capabilities"]) if payload else
                                      design.get("payload") == "surface-probe"):
        failure = "La carga no incluye un módulo de descenso."
    elif payload and target in {"transfer", "visit", "escape"} and "maneuver" not in payload["capabilities"]:
        failure = "La carga no incluye propulsión para la transferencia."

    physical_check = None
    if payload:
        limits = launcher_limits(design)
        if payload["mass"] > limits["mass"]:
            physical_check = {"stage": "ascent", "reason": "Fallo en ascenso: la carga excede la masa admisible."}
        elif payload["diameter"] > limits["diameter"] or payload["height"] > limits["height"]:
            physical_check = {"stage": "deployment", "reason": "Fallo de cofia: la carga excede el gálibo útil."}
        elif margin < 0:
            physical_check = {"stage": "ascent", "reason": failure}

    keys = form.get("objectives") or ([form["contrato"]] if form.get("contrato") else [])
    assigned = {}
    for key in dict.fromkeys(keys):
        if key not in CONTRACTS:
            raise AgencyError("Selecciona una misión del catálogo.")
        race = state["contracts"].get(key, {})
        if not preview and (race.get("state") != "open" or race["entries"].get(actor) != "accepted"):
            raise AgencyError("Solo puedes asignar misiones inscritas y disponibles.")
        assigned[key] = race["deadline"] if race.get("state") == "open" else None
    contract_key = next(iter(assigned), "")

    return {
        "name": name(form), "design": design["name"], "target": target, "owner": actor,
        "status": "scheduled", "start": start, "requested": requested, "site": site, "insertion": start_insertion,
        "transition": insertion if orbital else start + 300,
        "end": insertion + travel + hours * 3600 if orbital else start + 900,
        "orbit": asdict(orbit) if orbit else None, "altitude": altitude,
        "margin": round(margin, 2), "capacity": capacity, "demand": round(demand, 2),
        "failure": physical_check["reason"] if physical_check else failure, "physical_check": physical_check,
        "contract": contract_key, "launch_fee": config.LAUNCH_FEE if payload else 0,
        "cost": design_cost(design) + (payload["cost"] + config.LAUNCH_FEE if payload else 0),
        "launcher_cost": design_cost(design), "period": orbit.period if orbit else None,
        "contract_deadline": assigned.get(contract_key), "objectives": assigned,
        "vehicle_id": vehicle_id, "body": center, "arrival": insertion + travel, "travel": travel,
        "transfer_delta_v": delta_v, "payload": design.get("payload"),
        "payload_unit": payload_id if payload and not payload_id.startswith("catalog:") else None,
        "payload_name": payload["name"] if payload else None,
        "payload_cost": payload["cost"] if payload else 0,
        "payload_capabilities": payload["capabilities"] if payload else None,
        "stages": {"core": design["core"], "upper": design["upper"]},
        "payload_size": [payload["diameter"], payload["height"]] if payload else None,
    }


def flight_objectives(flight):
    if "objectives" in flight:
        return flight["objectives"]
    return {flight["contract"]: flight["contract_deadline"]} if flight["contract"] else {}


def objective_failure(flight, key):
    target = flight["target"]
    required_target = CONTRACTS[key][1]
    if target != required_target and not (target == "transfer" and required_target == "orbital"):
        return "El vuelo no alcanzó el régimen requerido."
    capabilities = flight.get("payload_capabilities")
    if key == "relay" and ("relay" not in capabilities if capabilities is not None else flight.get("payload") != "survey-relay"):
        return "No se desplegó la antena requerida."
    if key == "earth_mapping" and (flight["altitude"] > 800 or
                                   ("mapping" not in capabilities if capabilities is not None else flight.get("payload") != "survey-relay")):
        return "La cartografía requiere una cámara operativa a 800 km o menos."
    if key == "resilience" and capabilities is not None and "resilient_relay" not in capabilities:
        return "La carga no lleva un retransmisor con respaldo de emergencia."
    if key == "resilience" and flight["end"] - flight.get("arrival", flight["transition"]) < 2 * 3600:
        return "Se requieren dos horas de operaciones."
    if key == "lunar_probe" and flight.get("body") != "Moon":
        return "La sonda no llegó a la superficie lunar."
    if key in {"lunar_probe", "solar_research", "deep_space"} and capabilities is not None and "science" not in capabilities:
        return "La carga no lleva un instrumento científico."
    return None


def flight_evaluation(state, plan, *, contract=None):
    actor = plan["owner"]
    agency = state["agencies"][actor]
    key = contract or plan["contract"]
    race = state["contracts"].get(key, {})
    deadline = None
    rival_finish = None
    if key:
        if race.get("state") == "open":
            deadline = race["deadline"]
            rival_finish = min((
                mission["end"] for mission in state["missions"].values()
                if mission["owner"] != actor and flight_objectives(mission).get(key) == deadline
                and mission["status"] not in FINISHED and not mission["failure"]
                and not objective_failure(mission, key)
            ), default=None)
        else:
            deadline = state["time"] + CONTRACTS[key][3]
    finish = flight_finish(plan)
    eligible = bool(key and not plan["failure"] and finish <= deadline and not objective_failure(plan, key))
    purchase = ((0 if plan.get("vehicle_id") else plan.get("launcher_cost", plan["cost"]))
                + (0 if plan.get("payload_unit") else plan.get("payload_cost", 0))
                + plan.get("launch_fee", 0))
    budget = flight_budget(
        capital=agency["balance"], launch=purchase, hourly=upkeep(agency),
        seconds=finish - state["time"],
        prize=contract_reward(CONTRACTS[key][2], agency["alliance"]) if key else 0,
        eligible=eligible,
    )
    budget.update(
        deadline=deadline, rival_finish=rival_finish,
        rival_ahead=rival_finish is not None and rival_finish <= finish,
        affordable=agency["balance"] >= purchase,
        other_possible_prizes=other_contract_prizes(state, actor, key, finish),
    )
    return budget


def flight_finish(plan):
    if check := plan.get("physical_check"):
        if check["stage"] == "ascent" and plan["target"] != "suborbital":
            return plan["insertion"]
        return plan["transition"]
    return plan["transition"] + 600 if plan["failure"] else plan["end"]


def other_contract_prizes(state, actor, excluded, finish):
    agency = state["agencies"][actor]
    return sum(
        contract_reward(CONTRACTS[key][2], agency["alliance"])
        for mission in state["missions"].values()
        for key, deadline in flight_objectives(mission).items()
        if mission["owner"] == actor and key != excluded and not objective_failure(mission, key)
        and mission["status"] not in FINISHED and not mission["failure"]
        and (race := state["contracts"].get(key)) and race["state"] == "open"
        and race["entries"].get(actor) == "assigned"
        and race["deadline"] == deadline
        and mission["end"] <= min(finish, race["deadline"])
    )


def compare_objects(state, first, second, hours):
    a = required(state, "objects", first, "Selecciona un primer objeto del registro.")
    b = required(state, "objects", second, "Selecciona un segundo objeto del registro.")
    if first == second:
        raise AgencyError("Selecciona dos objetos distintos.")
    if Orbit(**a["orbit"]).body != Orbit(**b["orbit"]).body:
        raise AgencyError("Los objetos orbitan cuerpos distintos; no hay un encuentro local que calcular.")
    start = state["time"]
    removals = [obj["remove"] for obj in (a, b) if obj["remove"] is not None]
    end = min([start + hours * 3600, *removals])
    warning, impact = orbital_encounter(Orbit(**a["orbit"]), Orbit(**b["orbit"]), start, end)
    return {"start": start, "end": end, "warning": warning, "impact": impact,
            "first": a["name"], "second": b["name"]}


def forecast(state, plan):
    if not plan["orbit"] or plan["failure"]:
        return []
    orbit = Orbit(**plan["orbit"])
    start = orbit.epoch
    end = max(plan["end"], start + 24 * 3600)
    candidates = [
        (obj["name"], obj["orbit"], obj["remove"])
        for obj in state["objects"].values()
    ]
    candidates.extend(
        (mission["name"], mission["orbit"], None)
        for mission in state["missions"].values()
        if mission["status"] in {"scheduled", "ascent", "insertion", "transfer"}
        and mission["orbit"] and not mission["failure"]
    )
    encounters = []
    for label, data, removal in candidates:
        other = Orbit(**data)
        lo = max(start, other.epoch)
        hi = end if removal is None else min(end, removal)
        warning, impact = orbital_encounter(orbit, other, lo, hi)
        if warning is not None:
            encounters.append((label, warning, impact))
    return sorted(encounters, key=lambda event: event[1])


def cancellation_reason(form):
    key = choice(form, "motivo", CANCEL_REASONS)
    if key != "otros":
        return CANCEL_REASONS[key]
    detail = form.get("detalle", "").strip()
    if not 1 <= len(detail) <= 240:
        raise AgencyError("Escribe un motivo de cancelación de entre 1 y 240 caracteres.")
    return f"Otros: {detail}"


def pending_plan(state, key, actor):
    plan = required(state, "plans", key, "Planificación desconocida.")
    if plan["owner"] != actor or plan["status"] != "pending":
        raise AgencyError("Solo puedes gestionar planificaciones pendientes de tu agencia.")
    return plan


def save_plan(state, form, actor):
    choice(form, "zona", LAUNCH_SITES)
    if form.get("payload_unit", "").startswith("catalog:"):
        raise AgencyError("Compra una unidad del catálogo antes de guardar el plan.")
    plan = flight_plan(state, form, actor=actor, preview=True)
    key = form.get("plan_id")
    previous = pending_plan(state, key, actor) if key else None
    key = key or identifier(state)
    state["plans"][key] = {
        "owner": actor, "name": plan["name"], "status": "pending", "created": previous["created"] if previous else state["time"],
        "form": {**{field: form[field] for field in PLAN_FIELDS if field in form},
                 "objectives": list(flight_objectives(plan))},
    }
    return key


def authorize_flight(state, form, actor, *, plan_id=None, immediate=False):
    agency = state["agencies"][actor]
    mission = flight_plan(state, form, actor=actor, immediate=immediate)
    if active_missions(state, actor) >= agency["staff"]["operaciones"]:
        raise AgencyError("Cada misión activa necesita una persona de operaciones.")
    vehicle_id = mission["vehicle_id"]
    if vehicle_id is None:
        raise AgencyError("No queda ninguna unidad lista. Compra una en el Almacén de vehículos.")
    if form.get("aceptar") != "si":
        if mission["failure"] and not mission["physical_check"]:
            raise AgencyError("Confirma el riesgo de fallo antes de autorizar el vuelo.")
        if forecast(state, mission):
            raise AgencyError("Se prevé un encuentro. Cambia la órbita o confirma el riesgo.")
    spend(agency, mission["launch_fee"])
    state["vehicles"][vehicle_id]["reserved"] = True
    if mission["payload_unit"]:
        state["payload_units"][mission["payload_unit"]]["reserved"] = True
    for key in flight_objectives(mission):
        state["contracts"][key]["entries"][actor] = "assigned"
    if plan_id is not None:
        mission["plan_id"] = plan_id
        state["plans"][plan_id].update(status="scheduled", start=mission["start"])
    state["missions"][identifier(state)] = mission
    log(state, f"{agency['name']} · Misión programada: {mission['name']}.")
    if mission["start"] <= state["time"]:
        lift_off(state, mission)


def action(state, kind, form, *, actor=None):
    actor = actor or state["player"]
    agency = state["agencies"][actor]
    if is_closed(agency):
        raise AgencyError("La agencia está inoperativa y no puede emitir órdenes.")
    if kind == "warp":
        warp = number(form, "ritmo", 0, 1000, int)
        if actor != state["player"] or warp not in WARPS:
            raise AgencyError("Multiplicador no disponible.")
        state["warp"] = warp
    elif kind == "rename":
        agency["name"] = name(form)
        log(state, f"Nuevo nombre de la agencia: {agency['name']}.")
    elif kind == "identity":
        update_identity(agency, form)
        log(state, f"{agency['name']} actualizó su identidad.")
    elif kind in {"hire", "fire"}:
        role = choice(form, "puesto", ROLES)
        count = agency["staff"][role]
        if kind == "hire":
            if count >= 12:
                raise AgencyError("Se ha alcanzado el límite de esta sección.")
            spend(agency, 3000)
            agency["staff"][role] += 1
        elif not count:
            raise AgencyError("No hay personal de ese puesto.")
        elif role == "operaciones" and count <= active_missions(state, actor):
            raise AgencyError("Cada misión activa necesita una persona de operaciones.")
        else:
            agency["staff"][role] -= 1
        log(state, f"{agency['name']} · Personal de {ROLES[role][0]}: {agency['staff'][role]}.")
    elif kind == "alliance":
        propose_alliance(state, actor, form.get("socio", ""))
    elif kind == "alliance_reply":
        reply_alliance(state, actor, choice(form, "respuesta", {"aceptar", "rechazar"}) == "aceptar")
    elif kind == "alliance_end":
        partner = agency["alliance"]
        if not partner:
            raise AgencyError("No hay una alianza activa.")
        state["agencies"][partner]["alliance"] = agency["alliance"] = ""
        log(state, f"{agency['name']} disolvió su alianza con {state['agencies'][partner]['name']}.")
    elif kind == "contract":
        key = choice(form, "contrato", CONTRACTS)
        race = state["contracts"].get(key)
        if not race or (race["state"] != "open" and race["reopen"] <= state["time"]):
            race = {"state": "open", "deadline": state["time"] + CONTRACTS[key][3],
                    "entries": {}, "winner": None, "reopen": None}
            state["contracts"][key] = race
        if race["state"] != "open" or actor in race["entries"]:
            raise AgencyError("No puedes inscribirte en esta ronda.")
        race["entries"][actor] = "accepted"
        log(state, f"{agency['name']} se inscribió en {CONTRACTS[key][0]}.")
    elif kind == "design":
        if not agency["staff"]["ingenieria"]:
            raise AgencyError("Contrata personal de ingeniería para diseñar vehículos.")
        design = {"name": name(form)}
        for field, key, _, parts in LAUNCHER_SLOTS:
            design[key] = (NO_UPPER if key == "upper" and form.get(field) == NO_UPPER
                           else choice(form, field, parts))
        if form.get("carga"):
            design["payload"] = choice(form, "carga", PAYLOADS)
        agency["designs"][identifier(state)] = design
        log(state, f"{agency['name']} · Diseño guardado: {design['name']}.")
    elif kind == "discard_design":
        key = form.get("id")
        design = required(agency, "designs", key, "Diseño desconocido.")
        del agency["designs"][key]
        log(state, f"Diseño archivado: {design['name']}. Los vuelos existentes no cambian.")
    elif kind in {"manufacture", "list_vehicle", "unlist_vehicle", "buy_vehicle"}:
        return vehicle_orders(state, actor, kind, form)
    elif kind in {"design_payload", "manufacture_payload", "buy_payload"}:
        return payload_order(state, actor, kind, form)
    elif kind == "save_plan":
        return save_plan(state, form, actor)
    elif kind in {"schedule_plan", "launch_plan", "cancel_plan"}:
        key = form.get("id")
        plan = pending_plan(state, key, actor)
        if kind == "cancel_plan":
            reason = cancellation_reason(form)
            plan.update(status="cancelled", reason=reason)
            log(state, f"{agency['name']} · Planificación cancelada: {plan['name']}. {reason}")
        else:
            authorize_flight(state, {**plan["form"], "aceptar": form.get("aceptar")},
                             actor, plan_id=key, immediate=kind == "launch_plan")
    elif kind == "launch":
        authorize_flight(state, form, actor)
    elif kind == "abort":
        mission = required(state, "missions", form.get("id"), "Misión desconocida.")
        if mission["owner"] != actor:
            raise AgencyError("Solo puedes dirigir misiones de tu agencia.")
        if mission["status"] not in {"scheduled", "ascent", "insertion", "flight"}:
            raise AgencyError("Solo se puede cancelar antes de alcanzar la órbita.")
        reason = cancellation_reason(form)
        if mission["status"] == "scheduled" and "vehicle_id" not in mission:
            agency["balance"] += mission["cost"]
        end_mission(state, mission, "aborted", reason)
    elif kind == "deorbit":
        obj = required(state, "objects", form.get("id"), "Objeto desconocido.")
        if obj.get("owner") != actor or obj["remove"] is not None:
            raise AgencyError("No puedes retirar ese objeto.")
        spend(agency, 5000)
        obj["remove"] = state["time"] + 1800
        log(state, f"Retirada programada: {obj['name']} dejará la órbita en 30 min.")
    elif kind == "buy":
        obj = required(state, "objects", form.get("id"), "Objeto desconocido.")
        if not for_sale(state, obj):
            raise AgencyError("Ese objeto no está en venta.")
        price = valuation(state, obj)["price"]
        seller = state["agencies"][obj["owner"]]
        spend(agency, price)
        obj.update(owner=actor, acquired=state["time"])
        log(state, f"{agency['name']} compró {obj['name']} a {seller['name']} por {money(price)}.")
    else:
        raise AgencyError("Orden desconocida.")


def end_mission(state, mission, status, reason):
    if status == "aborted" and mission["status"] == "scheduled" and mission.get("vehicle_id"):
        state["vehicles"][mission["vehicle_id"]]["reserved"] = False
        if mission.get("payload_unit"):
            state["payload_units"][mission["payload_unit"]]["reserved"] = False
        state["agencies"][mission["owner"]]["balance"] += mission.get("launch_fee", 0)
    if status == "aborted" and mission["status"] == "scheduled" and "plan_id" in mission:
        state["plans"][mission["plan_id"]].update(status="cancelled", reason=reason)
    mission["status"] = status
    mission["result"] = reason
    mission["ended"] = state["time"]
    actor = mission["owner"]
    agency = state["agencies"][actor]
    results = mission["objective_results"] = {}
    for key, deadline in flight_objectives(mission).items():
        contract = state["contracts"].get(key)
        check = objective_failure(mission, key) if status == "completed" else "El vuelo no se completó."
        owns_round = (contract and contract["state"] == "open" and contract["entries"].get(actor) == "assigned"
                      and contract["deadline"] == deadline)
        if not check and (not owns_round or state["time"] > deadline):
            check = "La ronda terminó sin adjudicarse a este vuelo."
        if not check:
            reward = contract_reward(CONTRACTS[key][2], agency["alliance"])
            agency["balance"] += reward
            agency["wins"] += 1
            contract.update(state="won", winner=actor, reopen=state["time"] + 7200)
            results[key] = {"status": "completed", "reason": f"Premio: {money(reward)}."}
        else:
            if owns_round:
                contract["entries"][actor] = "accepted"
            results[key] = {"status": "failed", "reason": check}
        log(state, f"{mission['name']} · {CONTRACTS[key][0]}: {results[key]['reason']}")
    log(state, f"{mission['name']}: {reason}")


def charge_time(state, time):
    for agency in state["agencies"].values():
        if is_closed(agency):
            continue
        accrued = agency["upkeep_fraction"] + operating_cost(upkeep(agency), time - state["time"])
        due = int(accrued + 1e-9)
        agency["upkeep_fraction"] = accrued - due
        agency["balance"] -= due
    state["time"] = time


def mission_boundary(mission):
    """Instante del próximo hito de un vuelo sin terminar."""
    status = mission["status"]
    if status == "scheduled":
        return mission["start"]
    if status == "ascent":
        return mission["insertion"] if mission["target"] != "suborbital" else mission["transition"]
    if status == "insertion":
        return mission["transition"]
    return mission["arrival"] if status == "transfer" else mission["end"]


def next_boundary(state, target, decided=()):
    boundaries = [target]
    boundaries.extend(mission_boundary(mission) for mission in state["missions"].values()
                      if mission["status"] not in FINISHED)
    boundaries.extend(c["deadline"] for c in state["contracts"].values() if c["state"] == "open")
    for actor, agency in state["agencies"].items():
        if is_closed(agency):
            continue
        if agency["controller"] == "bot" and actor not in decided:
            boundaries.append(max(state["time"], agency["next_turn"]))
        # A whole second keeps insolvency independent of tick size and rounding.
        boundaries.append(max(state["time"], floor(state["time"] + runway(agency)) + 1))
    boundaries.extend(o["remove"] for o in state["objects"].values() if o["remove"] is not None)
    return min(boundaries)


def collisions(state, start, end):
    earliest = None
    for (a_key, a), (b_key, b) in combinations(state["objects"].items(), 2):
        hit = first_approach(Orbit(**a["orbit"]), Orbit(**b["orbit"]), start, end, COLLISION_KM)
        if hit and (earliest is None or hit[0] < earliest[0]):
            earliest = hit[0], a_key, b_key
    return earliest


def resolve_collision(state, first, second):
    a = state["objects"].pop(first)
    b = state["objects"].pop(second)
    log(state, f"Colisión orbital: {a['name']} × {b['name']}. Ambos objetos se perdieron.")
    for obj in (a, b):
        if obj["mission"] is not None:
            mission = state["missions"][obj["mission"]]
            if mission["status"] == "orbit":
                end_mission(state, mission, "collision", "Vehículo perdido durante las operaciones orbitales.")


def lift_off(state, mission):
    if mission.get("vehicle_id"):
        del state["vehicles"][mission["vehicle_id"]]
    if mission.get("payload_unit"):
        del state["payload_units"][mission["payload_unit"]]
    mission.update(status="ascent", launched_at=state["time"])
    if "plan_id" in mission:
        state["plans"][mission["plan_id"]]["status"] = "launched"
    log(state, f"Despegue: {mission['name']}.")


def bot_turn(state, actor, decide=None):
    agency = state["agencies"][actor]
    label, _, key, interval = BOT_PROFILES[actor]
    now = state["time"]
    agency["next_turn"] = now + interval
    sender = state["offers"].get(actor)
    if sender:
        prospect = state["agencies"][sender]
        reply_alliance(state, actor, prospect["balance"] >= 40_000 and (actor == "aurora" or prospect["wins"] > 0))
    elif actor == "meridiano" and agency["wins"] and not agency["alliance"]:
        busy = set(state["offers"]) | set(state["offers"].values())
        if actor not in busy and agency["balance"] >= 75_000:
            partner = next((key for key, candidate in owned_agencies(state).items()
                            if key not in busy and not candidate["alliance"] and not is_closed(candidate)), None)
            if partner is not None:
                action(state, "alliance", {"socio": partner}, actor=actor)

    finished_objects = [
        obj_id for obj_id, obj in state["objects"].items()
        if obj.get("owner") == actor and obj["remove"] is None and "acquired" not in obj
        and state["missions"][obj["mission"]]["status"] == "completed"
    ]
    if len(finished_objects) >= 2 and agency["balance"] >= 75_000:
        action(state, "deorbit", {"id": finished_objects[0]}, actor=actor)
    if not any(obj.get("owner") == actor and "acquired" in obj for obj in state["objects"].values()):
        offers = [(valuation(state, obj)["price"], obj_id) for obj_id, obj in state["objects"].items()
                  if for_sale(state, obj)]
        if offers and min(offers)[0] + BOT_PURCHASE_RESERVE <= agency["balance"]:
            action(state, "buy", {"id": min(offers)[1]}, actor=actor)
    if actor == "zenit" and agency["wins"] and not any(
        unit["owner"] == actor and unit["price"] is not None for unit in state["vehicles"].values()
    ):
        stock = flight_designs(agency)
        if stock:
            blueprint, design = next(iter(stock.items()))
            cost = design_cost(design)
            if agency["balance"] >= BOT_MARKET_RESERVE + cost:
                unit = action(state, "manufacture", {"id": blueprint}, actor=actor)
                action(state, "list_vehicle", {"id": unit, "price": str(cost + cost // 10)}, actor=actor)
    if active_missions(state, actor) >= agency["staff"]["operaciones"]:
        return
    race = state["contracts"].get(key)
    if race and race["state"] != "open" and race["reopen"] > now:
        return
    target = CONTRACTS[key][1]
    orbital = target == "orbital"
    designs = flight_designs(agency)
    default_design = {"core": "electron-s1", "upper": "electron-s2" if orbital else NO_UPPER}
    blueprint = next(iter(designs.values()), default_design)
    if agency["balance"] < design_cost(blueprint) + 10_000 or not agency["staff"]["ingenieria"]:
        return
    if not designs:
        action(state, "design", {"nombre": f"{label} · Electron",
                                **{field: blueprint[key] for field, key, _, _ in LAUNCHER_SLOTS}}, actor=actor)
        designs = flight_designs(agency)
    design = next(iter(designs))
    if race and race["state"] == "open" and race["entries"].get(actor) == "assigned":
        return
    preferred_site = BOT_SITES[actor]
    site = min(LAUNCH_SITES, key=lambda zone: (
        launch_slot(state, zone, now + 120), zone != preferred_site,
    ))
    form = {"nombre": f"{label} · Vuelo {state['next_id']}", "vehiculo": design,
            "objetivo": target, "espera": "2", "inclinacion": "51.6",
            "nodo": "30", "horas": "2", "zona": site}
    if "payload" not in blueprint:
        form["payload_unit"] = next(iter(ready_payloads(state, actor)), "catalog:telemetry_probe")
    candidates = {}
    options = {
        "esperar": {"acción": "No inscribirse ni lanzar en este turno",
                    "gasto_fijo_hasta_turno_siguiente": round(operating_cost(upkeep(agency), interval)),
                    "segundos_hasta_turno_siguiente": interval},
    }
    orbit_options = ((420, 0), (420, 90), (440, 0), (460, 0)) if orbital else ((105, 0),)
    for altitude, phase in orbit_options:
        candidate = {**form, "altitud": str(altitude), "fase": str(phase)}
        plan = flight_plan(state, candidate, actor=actor, preview=True)
        budget = flight_evaluation(state, plan, contract=key)
        if (not budget["affordable"] or budget["reserve"] < 10_000 or budget["net_if_won"] <= 0
                or plan["failure"] or (not decide and budget["rival_ahead"]) or forecast(state, plan)):
            continue
        option = f"volar_{altitude}_{phase}"
        candidates[option] = candidate
        options[option] = {
            "acción": "Competir por el contrato y programar el vuelo",
            **budget, "altitud_km": altitude, "fase_grados": phase if orbital else None,
            "margen": plan["margin"], "encuentros_previstos": 0,
            "espera_zona": plan["start"] - plan["requested"],
        }
    default = choose_by_utility(actor, now, options)
    choice, source = default, "utilidad"
    if decide is not None:
        scope = (key, race["state"], race["deadline"]) if race else (key, None, None)
        context = {"estrategia": BOT_PROFILES[actor][1], "contrato": CONTRACTS[key][0],
                   "capital": agency["balance"], "gasto_fijo_por_hora": upkeep(agency),
                   "segundos_simulados_actuales": now}
        choice, source = decide(actor, scope, context, options, default)
    if choice not in candidates:
        log(state, f"{label} · {source}: {'decisión aplazada' if choice is None else 'decidió esperar'}.")
        return
    if not find_ready_vehicle(state, actor, design)[0]:
        action(state, "manufacture", {"id": design}, actor=actor)
    selected = candidates[choice]
    if selected.get("payload_unit") == "catalog:telemetry_probe":
        selected["payload_unit"] = action(state, "buy_payload", {"id": "telemetry_probe"}, actor=actor)
    if not race or race["state"] != "open" or actor not in race["entries"]:
        action(state, "contract", {"contrato": key}, actor=actor)
    log(state, f"{label} · {source}: eligió competir por {CONTRACTS[key][0]}.")
    plan_id = action(state, "save_plan", {**selected, "contrato": key}, actor=actor)
    action(state, "schedule_plan", {"id": plan_id}, actor=actor)


def arrive(state, key, flight):
    if flight["orbit"]:
        flight["status"] = "orbit"
        state["objects"][key] = {"name": flight["name"], "orbit": flight["orbit"],
                                 "remove": None, "mission": key, "owner": flight["owner"]}
        log(state, f"{flight['name']}: órbita confirmada.")
    else:
        flight["status"] = "surface"
        state["probes"][key] = {"name": flight["name"], "owner": flight["owner"], "body": flight["body"]}
        log(state, f"{flight['name']}: sonda en superficie.")


def settle(state, decide=None, decided=None):
    now = state["time"]
    # Un vuelo que termina justo en el plazo aún puede ganar.
    for key, mission in state["missions"].items():
        status = mission["status"]
        if status == "scheduled" and mission["start"] <= now:
            lift_off(state, mission)
        elif status == "ascent" and (check := mission.get("physical_check")) and check["stage"] == "ascent" and (
            mission["insertion"] if mission["target"] != "suborbital" else mission["transition"]
        ) <= now:
            end_mission(state, mission, "failed", check["reason"])
        elif status == "ascent" and mission["target"] != "suborbital" and mission["insertion"] <= now:
            mission["status"] = "insertion"
            log(state, f"Inserción: {mission['name']}.")
        elif status in {"ascent", "insertion"} and mission["transition"] <= now:
            if mission.get("physical_check"):
                end_mission(state, mission, "failed", mission["physical_check"]["reason"])
            elif mission["failure"]:
                mission["status"] = "flight"
                mission["end"] = now + 600
                log(state, f"{mission['name']}: objetivo no alcanzado; trayectoria de retorno.")
            elif mission.get("travel"):
                mission["status"] = "transfer"
                log(state, f"{mission['name']}: salida de la órbita de aparcamiento.")
            elif mission["orbit"]:
                arrive(state, key, mission)
            else:
                mission["status"] = "flight"
        elif status == "transfer" and mission["arrival"] <= now:
            arrive(state, key, mission)
        elif status in {"orbit", "flight", "surface"} and mission["end"] <= now:
            if mission["failure"]:
                end_mission(state, mission, "failed", mission["failure"])
            else:
                end_mission(state, mission, "completed", "Carga recuperada." if status == "flight" else "Operaciones finalizadas.")
    for key, contract in state["contracts"].items():
        if contract["state"] == "open" and contract["deadline"] <= now:
            contract.update(state="expired", reopen=now)
            log(state, f"Plazo agotado sin ganador: {CONTRACTS[key][0]}.")
    for key, obj in list(state["objects"].items()):
        if obj["remove"] is not None and obj["remove"] <= now:
            del state["objects"][key]
            mission = state["missions"][obj["mission"]]
            if mission["status"] == "orbit":
                end_mission(state, mission, "aborted", "Retirada antes de completar las operaciones.")
            log(state, f"{obj['name']}: retirada orbital confirmada.")
    # Las recompensas del mismo instante cuentan antes de comprobar la solvencia.
    for actor, agency in state["agencies"].items():
        if not is_closed(agency) and agency["balance"] < 0:
            close_agency(state, actor, "quiebra")
    if is_closed(state["agencies"][state["player"]]):
        state["warp"] = 0
        return
    for actor, agency in state["agencies"].items():
        if (agency["controller"] == "bot" and not is_closed(agency) and agency["next_turn"] <= now
                and (decided is None or actor not in decided)):
            bot_turn(state, actor, decide)
            if decided is not None:
                decided.add(actor)


def advance(state, seconds, *, decide=None, coalesce=False):
    target = state["time"] + seconds
    decided = set() if coalesce else None
    while not is_closed(state["agencies"][state["player"]]):
        boundary = next_boundary(state, target, decided or ())
        hit = collisions(state, state["time"], boundary)
        if hit:
            charge_time(state, hit[0])
            resolve_collision(state, hit[1], hit[2])
            state["warp"] = 0
            target = state["time"]
        else:
            charge_time(state, boundary)
            settle(state, decide, decided)
            # Una inserción al final del salto todavía puede colisionar.
            if boundary == target and not collisions(state, boundary, boundary):
                break
    if decided:
        for actor in decided:
            company = state["agencies"][actor]
            due = company["next_turn"]
            if due <= state["time"]:
                interval = BOT_PROFILES[actor][3]
                company["next_turn"] = due + (floor((state["time"] - due) / interval) + 1) * interval
    if is_closed(state["agencies"][state["player"]]):
        replacement = next((key for key, agency in owned_agencies(state).items() if not is_closed(agency)), None)
        if replacement is not None:
            switch_agency(state, replacement)


def sync_clock(state, wall, *, decide=None):
    previous = state["wall"]
    state["wall"] = wall
    gap = 0 if previous is None else wall - previous
    if previous is None or not 0 <= gap <= config.CLOCK_IDLE_TIMEOUT:
        if state["warp"]:
            log(state, "Reloj en pausa: se interrumpió la sincronización. Selecciona un ritmo para continuar.")
        state["warp"] = 0
        gap = 0
    advance(state, gap * state["warp"], decide=decide, coalesce=True)
