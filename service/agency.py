from dataclasses import asdict
from itertools import combinations
from math import floor, isfinite

import config
from service.calculations import (
    contract_reward, flight_budget, operating_cost, orbital_encounter, resale_price, seconds_until_insolvent,
)
from service.orbits import COLLISION_KM, Orbit, first_approach
from service.parts import CORES, DESIGN_SLOTS, NO_UPPER, PAYLOADS, UPPERS, current_design
from service.sim_date import new_start

WARPS = (0, 1, 5, 10, 50, 100, 1000)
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
}
BOT_PURCHASE_RESERVE = 150_000
CONTRACTS = {
    "microgravedad": ("Ensayo de microgravedad", "suborbital", 72_000, 12 * 3600),
    "observacion": ("Carrera de observación", "orbital", 155_000, 30 * 3600),
}
STATUS = {
    "scheduled": "Programada", "ascent": "Ascenso", "insertion": "Inserción",
    "flight": "Vuelo suborbital", "orbit": "En órbita · operaciones",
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
        "alliance": "", "designs": {}, "wins": 0,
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
        "player": PLAYER, "offers": {}, "contracts": {}, "missions": {}, "events": [],
        "objects": {
            "atlas": {"name": "Atlas-1", "orbit": asdict(Orbit(420, 51.6, 0, 0, 780)), "remove": None, "mission": None},
            "vela": {"name": "Vela-3", "orbit": asdict(Orbit(610, 74, 90, 160, 0)), "remove": None, "mission": None, "kind": "Residuo orbital"},
        },
    }


def upgrade_state(state):
    state.setdefault("utc_start", 0)
    if "vela" in state["objects"]:
        state["objects"]["vela"].setdefault("kind", "Residuo orbital")
    if "agencies" in state:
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
    return sum(parts[design[key]].cost for _, key, _, parts in DESIGN_SLOTS
               if design[key] != NO_UPPER)


def flight_margin(design, orbital, altitude, inclination):
    upper = UPPERS.get(design["upper"])
    capacity = CORES[design["core"]].points + (upper.points if upper else 0)
    demand = PAYLOADS[design["payload"]].points + (
        78 + altitude / 24 + abs(inclination - 28.5) / 8 if orbital else 28
    )
    return capacity - demand


def flight_plan(state, form, *, actor=None, preview=False):
    actor = actor or state["player"]
    agency = state["agencies"][actor]
    design = required(agency, "designs", form.get("vehiculo"), "Guarda y selecciona un vehículo.")
    if not current_design(design):
        raise AgencyError("Este diseño usa piezas retiradas. Guarda un diseño nuevo con el catálogo actual.")
    target = choice(form, "objetivo", {"orbital", "suborbital"})
    delay = number(form, "espera", 0, 1440)
    start = state["time"] + delay * 60
    orbital = target == "orbital"
    altitude = number(form, "altitud", 180, 2000, int) if orbital else 105
    inclination = number(form, "inclinacion", 0, 180) if orbital else 0
    node = number(form, "nodo", 0, 360) % 360 if orbital else 0
    phase = number(form, "fase", 0, 360) % 360 if orbital else 0
    hours = number(form, "horas", 1, 168) if orbital else 0
    start_insertion = start + 600
    insertion = start + 780
    orbit = Orbit(altitude, inclination, node, phase, insertion) if orbital else None
    margin = flight_margin(design, orbital, altitude, inclination)
    failure = None
    if margin < 0:
        failure = "Rendimiento insuficiente para alcanzar el objetivo."
    elif orbital and design["upper"] == NO_UPPER:
        failure = "Falta una etapa de inserción; el vehículo no circularizará."
    elif orbital and altitude < 200:
        failure = "Órbita demasiado baja para sostener las operaciones del modelo."

    contract_key = form.get("contrato", "")
    contract_deadline = None
    if contract_key:
        if contract_key not in CONTRACTS or CONTRACTS[contract_key][1] != target:
            raise AgencyError("Selecciona un contrato que coincida con el objetivo.")
        contract = state["contracts"].get(contract_key)
        if contract and contract["state"] != "open" and contract["reopen"] > state["time"]:
            raise AgencyError("La siguiente ronda de este contrato aún no está disponible.")
        if not preview and (not contract or contract["state"] != "open" or contract["entries"].get(actor) != "accepted"):
            raise AgencyError("Selecciona un contrato aceptado que coincida con el objetivo.")
        if contract and contract["state"] == "open":
            contract_deadline = contract["deadline"]

    return {
        "name": name(form), "design": design["name"], "target": target, "owner": actor,
        "status": "scheduled", "start": start, "insertion": start_insertion,
        "transition": insertion if orbital else start + 300,
        "end": insertion + hours * 3600 if orbital else start + 900,
        "orbit": asdict(orbit) if orbit else None, "altitude": altitude,
        "margin": round(margin, 2), "failure": failure, "contract": contract_key,
        "cost": design_cost(design), "period": orbit.period if orbit else None,
        "contract_deadline": contract_deadline,
    }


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
                if mission["owner"] != actor and mission["contract"] == key
                and mission["contract_deadline"] == deadline
                and mission["status"] not in FINISHED and not mission["failure"]
            ), default=None)
        else:
            deadline = state["time"] + CONTRACTS[key][3]
    finish = plan["transition"] + 600 if plan["failure"] else plan["end"]
    eligible = bool(key and not plan["failure"] and finish <= deadline)
    budget = flight_budget(
        capital=agency["balance"], launch=plan["cost"], hourly=upkeep(agency),
        seconds=finish - state["time"],
        prize=contract_reward(CONTRACTS[key][2], agency["alliance"]) if key else 0,
        eligible=eligible,
    )
    budget.update(
        deadline=deadline, rival_finish=rival_finish,
        rival_ahead=rival_finish is not None and rival_finish <= finish,
        affordable=agency["balance"] >= plan["cost"],
        other_possible_prizes=other_contract_prizes(state, actor, key, finish),
    )
    return budget


def other_contract_prizes(state, actor, excluded, finish):
    agency = state["agencies"][actor]
    return sum(
        contract_reward(CONTRACTS[key][2], agency["alliance"])
        for mission in state["missions"].values()
        if mission["owner"] == actor and (key := mission["contract"]) and key != excluded
        and mission["status"] not in FINISHED and not mission["failure"]
        and (race := state["contracts"].get(key)) and race["state"] == "open"
        and race["entries"].get(actor) == "assigned"
        and race["deadline"] == mission["contract_deadline"]
        and mission["end"] <= min(finish, race["deadline"])
    )


def compare_objects(state, first, second, hours):
    a = required(state, "objects", first, "Selecciona un primer objeto del registro.")
    b = required(state, "objects", second, "Selecciona un segundo objeto del registro.")
    if first == second:
        raise AgencyError("Selecciona dos objetos distintos.")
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
        if mission["status"] in {"scheduled", "ascent", "insertion"}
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
        for field, key, _, parts in DESIGN_SLOTS:
            design[key] = (NO_UPPER if key == "upper" and form.get(field) == NO_UPPER
                           else choice(form, field, parts))
        agency["designs"][identifier(state)] = design
        log(state, f"{agency['name']} · Diseño guardado: {design['name']}.")
    elif kind == "discard_design":
        key = form.get("id")
        design = required(agency, "designs", key, "Diseño desconocido.")
        del agency["designs"][key]
        log(state, f"Diseño archivado: {design['name']}. Los vuelos existentes no cambian.")
    elif kind == "launch":
        plan = flight_plan(state, form, actor=actor)
        if active_missions(state, actor) >= agency["staff"]["operaciones"]:
            raise AgencyError("Cada misión activa necesita una persona de operaciones.")
        if plan["failure"] and form.get("aceptar") != "si":
            raise AgencyError("Confirma el riesgo de fallo antes de programar.")
        if form.get("aceptar") != "si" and forecast(state, plan):
            raise AgencyError("Se prevé un encuentro. Cambia la órbita o confirma el riesgo.")
        spend(agency, plan["cost"])
        if plan["contract"]:
            state["contracts"][plan["contract"]]["entries"][actor] = "assigned"
        state["missions"][identifier(state)] = plan
        log(state, f"{agency['name']} · Misión programada: {plan['name']}.")
        if plan["start"] <= state["time"]:
            lift_off(state, plan)
    elif kind == "abort":
        mission = required(state, "missions", form.get("id"), "Misión desconocida.")
        if mission["owner"] != actor:
            raise AgencyError("Solo puedes dirigir misiones de tu agencia.")
        if mission["status"] not in {"scheduled", "ascent", "insertion", "flight"}:
            raise AgencyError("Solo se puede cancelar antes de alcanzar la órbita.")
        if mission["status"] == "scheduled":
            agency["balance"] += mission["cost"]
        end_mission(state, mission, "aborted", "Cancelación desde control.")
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
    mission["status"] = status
    mission["result"] = reason
    mission["ended"] = state["time"]
    key = mission["contract"]
    actor = mission["owner"]
    agency = state["agencies"][actor]
    contract = state["contracts"].get(key)
    if (contract and contract["state"] == "open" and contract["entries"].get(actor) == "assigned"
            and contract["deadline"] == mission["contract_deadline"]):
        if status == "completed":
            reward = contract_reward(CONTRACTS[key][2], agency["alliance"])
            agency["balance"] += reward
            agency["wins"] += 1
            contract.update(state="won", winner=actor, reopen=state["time"] + 7200)
            reason += f" Contrato ganado por {agency['name']}: +{reward:,} §."
        else:
            contract["entries"][actor] = "accepted"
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


def next_boundary(state, target):
    boundaries = [target]
    for mission in state["missions"].values():
        status = mission["status"]
        if status == "scheduled":
            boundaries.append(mission["start"])
        elif status == "ascent":
            boundaries.append(mission["insertion"] if mission["orbit"] else mission["transition"])
        elif status == "insertion":
            boundaries.append(mission["transition"])
        elif status in {"orbit", "flight"}:
            boundaries.append(mission["end"])
    boundaries.extend(c["deadline"] for c in state["contracts"].values() if c["state"] == "open")
    for agency in state["agencies"].values():
        if is_closed(agency):
            continue
        if agency["controller"] == "bot":
            boundaries.append(agency["next_turn"])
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
    mission["status"] = "ascent"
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
    if active_missions(state, actor) >= agency["staff"]["operaciones"]:
        return
    race = state["contracts"].get(key)
    if race and race["state"] != "open" and race["reopen"] > now:
        return
    target = CONTRACTS[key][1]
    orbital = target == "orbital"
    designs = flight_designs(agency)
    default_design = {"core": "electron-s1", "upper": "electron-s2" if orbital else NO_UPPER, "payload": "capstone"}
    blueprint = next(iter(designs.values()), default_design)
    if agency["balance"] < design_cost(blueprint) + 10_000 or not agency["staff"]["ingenieria"]:
        return
    if not designs:
        action(state, "design", {"nombre": f"{label} · CAPSTONE",
                                **{field: blueprint[key] for field, key, _, _ in DESIGN_SLOTS}}, actor=actor)
        designs = flight_designs(agency)
    design = next(iter(designs))
    if race and race["state"] == "open" and race["entries"].get(actor) == "assigned":
        return
    form = {"nombre": f"{label} · Vuelo {state['next_id']}", "vehiculo": design,
            "objetivo": target, "espera": "2", "inclinacion": "51.6",
            "nodo": "30", "horas": "2"}
    candidates = {}
    options = {
        "esperar": {"acción": "No inscribirse ni lanzar en este turno",
                    "gasto_fijo_hasta_turno_siguiente": round(operating_cost(upkeep(agency), interval)),
                    "segundos_hasta_turno_siguiente": interval},
    }
    orbit_options = ((420, 0), (420, 90), (440, 0), (460, 0)) if orbital else ((105, 0),)
    for altitude, phase in orbit_options:
        candidate = {**form, "altitud": str(altitude), "fase": str(phase)}
        plan = flight_plan(state, candidate, actor=actor)
        budget = flight_evaluation(state, plan, contract=key)
        if (not budget["affordable"] or budget["reserve"] < 10_000 or budget["net_if_won"] <= 0
                or plan["failure"] or forecast(state, plan)):
            continue
        option = f"volar_{altitude}_{phase}"
        candidates[option] = candidate
        options[option] = {
            "acción": "Competir por el contrato y programar el vuelo",
            **budget, "altitud_km": altitude, "fase_grados": phase if orbital else None,
            "margen": plan["margin"], "encuentros_previstos": 0,
        }
        if decide is None:
            break
    if not candidates:
        log(state, f"{label} aplazó el lanzamiento: no encontró un plan seguro y rentable dentro del plazo.")
        return
    default = next((option for option in candidates if not options[option]["rival_ahead"]), "esperar")
    choice, source = default, "reglas"
    if decide is not None:
        scope = (key, race["state"], race["deadline"]) if race else (key, None, None)
        context = {"estrategia": BOT_PROFILES[actor][1], "contrato": CONTRACTS[key][0],
                   "capital": agency["balance"], "gasto_fijo_por_hora": upkeep(agency),
                   "segundos_simulados_actuales": now}
        choice, source = decide(actor, scope, context, options, default)
    if choice not in candidates:
        log(state, f"{label} · {source}: {'decisión aplazada' if choice is None else 'decidió esperar'}.")
        return
    if not race or race["state"] != "open" or actor not in race["entries"]:
        action(state, "contract", {"contrato": key}, actor=actor)
    if decide is not None:
        log(state, f"{label} · {source}: eligió competir por {CONTRACTS[key][0]}.")
    action(state, "launch", {**candidates[choice], "contrato": key}, actor=actor)


def settle(state, decide=None):
    now = state["time"]
    # A mission finishing exactly at the deadline can still win the race.
    for key, mission in state["missions"].items():
        status = mission["status"]
        if status == "scheduled" and mission["start"] <= now:
            lift_off(state, mission)
        elif status == "ascent" and mission["orbit"] and mission["insertion"] <= now:
            mission["status"] = "insertion"
            log(state, f"Inserción: {mission['name']}.")
        elif status in {"ascent", "insertion"} and mission["transition"] <= now:
            if mission["failure"]:
                mission["status"] = "flight"
                mission["end"] = now + 600
                log(state, f"{mission['name']}: objetivo no alcanzado; trayectoria de retorno.")
            elif mission["orbit"]:
                mission["status"] = "orbit"
                state["objects"][key] = {"name": mission["name"], "orbit": mission["orbit"],
                                         "remove": None, "mission": key, "owner": mission["owner"]}
                log(state, f"{mission['name']}: órbita confirmada.")
            else:
                mission["status"] = "flight"
        elif status in {"orbit", "flight"} and mission["end"] <= now:
            if mission["failure"]:
                end_mission(state, mission, "failed", mission["failure"])
            else:
                end_mission(state, mission, "completed", "Operaciones finalizadas." if mission["orbit"] else "Carga recuperada tras un vuelo suborbital.")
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
    # Prizes earned at this instant count before checking solvency.
    for actor, agency in state["agencies"].items():
        if not is_closed(agency) and agency["balance"] < 0:
            close_agency(state, actor, "quiebra")
    if is_closed(state["agencies"][state["player"]]):
        state["warp"] = 0
        return
    for actor, agency in state["agencies"].items():
        if agency["controller"] == "bot" and not is_closed(agency) and agency["next_turn"] <= now:
            bot_turn(state, actor, decide)


def advance(state, seconds, *, decide=None):
    target = state["time"] + seconds
    while not is_closed(state["agencies"][state["player"]]):
        boundary = next_boundary(state, target)
        hit = collisions(state, state["time"], boundary)
        if hit:
            charge_time(state, hit[0])
            resolve_collision(state, hit[1], hit[2])
            state["warp"] = 0
            target = state["time"]
        else:
            charge_time(state, boundary)
            settle(state, decide)
            # An insertion exactly at the end of a tick still participates in collisions.
            if boundary == target and not collisions(state, boundary, boundary):
                break
    if is_closed(state["agencies"][state["player"]]):
        replacement = next((key for key, agency in owned_agencies(state).items() if not is_closed(agency)), None)
        if replacement is not None:
            switch_agency(state, replacement)


def sync_clock(state, wall, *, decide=None):
    previous = state["wall"]
    state["wall"] = wall
    if previous is None or not 0 <= wall - previous <= 5:
        state["warp"] = 0
    advance(state, (wall - previous) * state["warp"] if previous is not None else 0, decide=decide)
