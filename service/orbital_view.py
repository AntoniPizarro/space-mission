from service.agency import for_sale, is_closed, valuation
from service.celestial import bodies
from service.orbits import EARTH_RADIUS_KM, Orbit
from service.sim_date import simulated_date


def snapshot(state):
    """Authoritative circular-orbit state for the planner's display only."""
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
            "inclination": orbit.inclination,
            "node": orbit.node,
            "speed": orbit.speed,
            "period": period,
            "position": orbit.position(now),
            "quadrature": orbit.position(now + period / 4),
        })
    instant = simulated_date(state).replace(microsecond=0)
    celestial, rotation = bodies(instant)
    return {"time": now, "utc": instant.isoformat(), "warp": state["warp"], "radius": EARTH_RADIUS_KM,
            "objects": objects, "bodies": celestial, "earth_rotation": rotation}
