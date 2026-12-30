from service.agency import for_sale, is_closed, valuation
from service.celestial import bodies
from service.flight_profiles import DESTINATIONS, map_body
from service.orbits import EARTH_RADIUS_KM, Orbit
from service.sim_date import simulated_date


def snapshot(state):
    """Estado orbital y referencias visuales para el visor."""
    now = state["time"]
    objects = []
    for key, obj in state["objects"].items():
        orbit = Orbit(**obj["orbit"])
        owner = obj.get("owner")
        agency = state["agencies"].get(owner)
        mission = state["missions"].get(obj.get("mission"))
        period = orbit.period
        inactive = agency is not None and is_closed(agency)
        price = valuation(state, obj)["price"] if for_sale(state, obj) else None
        if obj["remove"] is not None:
            status = "Retirada programada"
        elif inactive:
            status = "Inoperativo"
        elif mission and mission["status"] == "orbit":
            status = "Operaciones activas"
        else:
            status = "En órbita"
        objects.append({
            "id": key,
            "name": obj["name"],
            "price": price,
            "group": "inactive" if inactive else "own" if owner == state["player"] else "rival" if agency else "external",
            "agency": agency["name"] if agency else None,
            "kind": obj.get("kind", "Carga en órbita" if mission else "Objeto de catálogo"),
            "status": status,
            "altitude": orbit.altitude,
            "body": map_body(orbit.body), "radius": orbit.body_radius,
            "inclination": orbit.inclination,
            "node": orbit.node,
            "speed": orbit.speed,
            "period": period,
            "position": orbit.position(now),
            "quadrature": orbit.position(now + period / 4),
        })
    instant = simulated_date(state).replace(microsecond=0)
    celestial, rotation = bodies(instant)
    if not any(body["id"] == "Halley" for body in celestial):
        body = DESTINATIONS["Halley"]
        celestial = [*celestial, {"id": "Halley", "name": "Halley", "kind": "Cometa · referencia",
                                  "radius": body.radius, "parent": "Sun", "position": None,
                                  "color": "#c6c1ac", "model": "Destino del simulador; posición no disponible."}]
    probes = []
    for key, probe in state["probes"].items():
        agency = state["agencies"][probe["owner"]]
        probes.append({"id": key, "name": probe["name"], "body": map_body(probe["body"]),
                       "agency": agency["name"], "inactive": is_closed(agency)})
    return {"time": now, "utc": instant.isoformat(), "warp": state["warp"], "radius": EARTH_RADIUS_KM,
            "probes": probes,
            "objects": objects, "bodies": celestial, "earth_rotation": rotation}
