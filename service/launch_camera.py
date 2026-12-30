"""Estado visual de la cámara de lanzamiento, derivado de los hitos del vuelo.

La trayectoria entre hitos es ilustrativa: no interviene en la simulación.
"""
from math import pi, sqrt

from service.agency import FINISHED, LAUNCH_SITES, STATUS, mission_boundary
from service.flight_profiles import DESTINATIONS
from service.orbits import EARTH_RADIUS_KM
from service.parts import FAIRINGS, NO_UPPER

# Medidas visuales aproximadas: altura y diámetro en metros, y toberas visibles.
CORE_SHAPES = {
    "electron-s1": (12.1, 1.2, 9), "vega-p80": (11.7, 3.0, 1), "vega-c-p120c": (13.5, 3.4, 1),
    "ariane6-llpm": (40, 5.4, 1), "saturn-v-sic": (42, 10, 5),
}
UPPER_SHAPES = {
    "electron-s2": (2.4, 1.2, 1), "electron-kick": (.8, 1.2, 1), "vega-z23": (8.4, 1.9, 1),
    "vega-z9": (4.1, 1.9, 1), "vega-avum": (2, 2.2, 1), "vega-c-z40": (8, 2.3, 1),
    "vega-c-avum-plus": (2, 2.4, 1), "ariane6-ulpm": (11.6, 5.4, 1), "saturn-v-sivb": (17.8, 6.6, 1),
}
BODY_COLORS = {
    "Earth": "#1d4a78", "Sun": "#ffd27a", "Moon": "#8d8d8a", "Venus": "#c9a869", "Mars": "#a5573a",
    "Phobos": "#7b7068", "Europa": "#c4b9a5", "Ceres": "#77736d", "Halley": "#6d6a63",
}
# Etiqueta y cámara que elige el modo automático.
PHASES = {
    "pad": ("En plataforma", "pad"), "ignition": ("Ignición", "pad"), "liftoff": ("Despegue", "pad"),
    "ascent": ("Ascenso", "tracking"), "staging": ("Separación de etapas", "tracking"),
    "insertion": ("Inserción", "orbital"), "transfer": ("En transferencia", "orbital"),
    "orbit": ("En órbita", "orbital"), "descent": ("Descenso", "tracking"),
    "landing": ("Aterrizaje", "tracking"), "landed": ("En superficie", "tracking"),
    "fall": ("Caída sin control", "tracking"), "abort": ("Vuelo cancelado", "tracking"),
    "breakup": ("Vehículo perdido", "tracking"), "impact": ("Impacto", "tracking"),
    "gone": ("Fuera de seguimiento", "orbital"),
}

HORIZON = 1.5  # segundos reales cubiertos por cada respuesta
SAMPLES = 8
RECENT = 120  # segundos simulados en que un vuelo terminado conserva la prioridad
IGNITION, LIFTOFF_END = 5, 20
BURNOUT, SEPARATION, UPPER_IGNITION, EVENT_LENGTH = 150, 156, 160, 12
PARKING_KM, FAILED_PEAK_KM, INSERTION_RANGE_KM = 250, 140, 1500
LANDING_OFFSET_KM = .35
SURFACE_APPROACH, SURFACE_PEAK_KM = 600, 100
LEGS_BEFORE, LEGS_LENGTH, LANDING_BURN = 60, 10, 45
BURST_LENGTH = 20
GRAVITY_KM = .0098


def clamp(value):
    return max(0.0, min(1.0, value))


def smooth(value):
    value = clamp(value)
    return value * value * (3 - 2 * value)


def burst_progress(since):
    # Empieza ya visible para que se distinga aunque el reloj esté en pausa.
    return clamp((since + 2) / BURST_LENGTH) if since >= 0 else 0


def has_upper(flight):
    return flight.get("stages", {}).get("upper") != NO_UPPER


def returns(flight):
    return flight["target"] == "suborbital" or bool(flight["failure"])


def arrival(flight):
    return flight.get("arrival", flight["transition"])


def center(flight, time):
    body = flight.get("body", "Earth")
    since = arrival(flight) - (SURFACE_APPROACH if flight["target"] == "surface" else 0)
    return body if not returns(flight) and time >= since else "Earth"


def peak_altitude(flight):
    parking = PARKING_KM if flight.get("travel") else flight["altitude"]
    return min(parking, FAILED_PEAK_KM) if flight["failure"] else parking


def landing(remaining, peak):
    return {"altitude": peak * smooth(remaining / SURFACE_APPROACH),
            "legs": clamp((LEGS_BEFORE - remaining) / LEGS_LENGTH),
            "throttle": 1 if 0 < remaining <= LANDING_BURN else 0}


def ascent_pose(flight, time):
    elapsed, duration = time - flight["start"], flight["transition"] - flight["start"]
    orbital = flight["target"] != "suborbital"
    progress = clamp(elapsed / duration)
    upper = has_upper(flight)
    if elapsed < 0:
        throttle = clamp(1 + elapsed / IGNITION)
    elif elapsed < BURNOUT:
        throttle = 1
    elif not upper:
        throttle = 0
    elif orbital and time >= flight["insertion"]:
        throttle = .6 if time < flight["transition"] else 0
    else:
        throttle = 1 if UPPER_IGNITION <= elapsed < min(duration - 20, flight["insertion"] - flight["start"] - 20) else 0
    return {
        "altitude": peak_altitude(flight) * smooth(progress),
        "downrange": INSERTION_RANGE_KM * progress ** 2 if orbital else 0,
        "pitch": 90 * smooth(elapsed / 420) if orbital else 0, "throttle": throttle,
        "smoke": throttle if elapsed < 0 else clamp(1 - (elapsed - 8) / 32),
        "separation": clamp((elapsed - SEPARATION) / EVENT_LENGTH) if upper else 0,
        "release": 0, "legs": 0,
    }


def flight_pose(flight, time):
    """Postura del vehículo en un instante, sin contar su resultado final."""
    transition = flight["transition"]
    pose = ascent_pose(flight, min(time, transition))
    if time <= transition:
        return pose
    pose["throttle"] = pose["smoke"] = 0
    since = time - transition
    if flight["failure"]:
        fallen = clamp(since / (flight["end"] - transition))
        pose["altitude"] *= 1 - fallen ** 2
        pose["downrange"] *= 1 + fallen / 4
        pose["pitch"] += since / 2
        return pose
    pose["release"] = clamp(since / EVENT_LENGTH)
    if flight["target"] == "suborbital":
        remaining = max(0, flight["end"] - time)
        pose.update(landing(remaining, pose["altitude"]), downrange=LANDING_OFFSET_KM * smooth(since / 300))
    elif flight["target"] == "surface" and time >= arrival(flight) - SURFACE_APPROACH:
        pose.update(landing(max(0, arrival(flight) - time), SURFACE_PEAK_KM), downrange=0, pitch=0)
    elif time < arrival(flight):
        progress = since / flight["travel"]
        pose["throttle"] = .6 if since < 180 else 0
        pose["altitude"] = (PARKING_KM + (flight["altitude"] - PARKING_KM) * smooth(progress)
                            if flight["target"] == "transfer" else PARKING_KM + since * 10)
    elif flight["orbit"]:
        circumference = 2 * pi * flight["orbit"].get("body_radius", EARTH_RADIUS_KM)
        pose.update(altitude=flight["altitude"],
                    downrange=pose["downrange"] + circumference * (time - arrival(flight)) / flight["period"])
    return pose


def flight_phase(flight, time):
    elapsed = time - flight["start"]
    if flight["status"] == "scheduled" and elapsed < 0:
        return "ignition" if elapsed >= -IGNITION else "pad"
    if time < flight["transition"]:
        if elapsed < LIFTOFF_END:
            return "liftoff"
        if has_upper(flight) and SEPARATION <= elapsed < SEPARATION + EVENT_LENGTH:
            return "staging"
        return "insertion" if flight["target"] != "suborbital" and time >= flight["insertion"] else "ascent"
    if flight["failure"]:
        return "fall"
    suborbital, surface = flight["target"] == "suborbital", flight["target"] == "surface"
    touchdown = flight["end"] if suborbital else arrival(flight)
    if suborbital or (surface and time >= touchdown - SURFACE_APPROACH):
        remaining = touchdown - time
        return "landed" if remaining <= 0 else "landing" if remaining <= LEGS_BEFORE else "descent"
    return "transfer" if time < touchdown else "orbit"


def camera_frame(flight, time, *, in_orbit=False):
    """Fotograma completo en un instante, incluido el desenlace del vuelo."""
    status = flight["status"]
    ended = flight.get("ended", time)
    lost = status in {"failed", "collision"}
    interrupted = status == "aborted" and (ended < flight["transition"] or returns(flight))
    pose = flight_pose(flight, ended if lost or interrupted else time)
    phase, burst = flight_phase(flight, time), 0
    since = max(0, time - ended)
    if lost:
        phase = "impact" if status == "failed" and ended > flight["transition"] else "breakup"
        burst = burst_progress(since)
    elif interrupted:
        impact = sqrt(2 * pose["altitude"] / GRAVITY_KM)
        phase = "abort" if since < impact else "impact"
        burst = burst_progress(since - impact)
        pose["altitude"] = max(0, pose["altitude"] - GRAVITY_KM * since ** 2 / 2)
        pose["pitch"] += min(since, impact) / 2
    elif status in FINISHED and phase != "landed" and not in_orbit:
        phase = "gone"
    if lost or interrupted or phase == "gone":
        pose["throttle"] = pose["smoke"] = 0
    label, camera = PHASES[phase]
    return {"time": time, "phase": phase, "label": label, "camera": camera,
            "burst": round(burst, 4), **{key: round(value, 5) for key, value in pose.items()}}


def shape(values):
    height, diameter, engines = values
    return {"height": height, "diameter": diameter, "engines": engines}


def vehicle_shape(flight):
    # Los guardados anteriores no consignan las etapas: se usa una silueta genérica.
    stages = flight.get("stages", {})
    core = stages.get("core", "electron-s1")
    _, diameter, height = FAIRINGS.get(core, FAIRINGS["electron-s1"])
    size = flight.get("payload_size") or (diameter * .6, height * .6)
    return {
        "core": shape(CORE_SHAPES.get(core, CORE_SHAPES["electron-s1"])),
        "upper": shape(UPPER_SHAPES.get(stages.get("upper"), UPPER_SHAPES["electron-s2"])) if has_upper(flight) else None,
        "fairing": {"diameter": diameter * 1.15, "height": height * 1.5},
        "payload": {"diameter": size[0], "height": size[1]},
    }


def priority(flight, now, warp):
    if flight["status"] in {"ascent", "insertion", "flight"}:
        return 0
    if flight["status"] in FINISHED:
        return 1 if now - flight["ended"] <= max(RECENT, 5 * warp) else 4
    return 2 if flight["status"] == "scheduled" else 3


def tracked_flights(state):
    """Vuelos propios que se pueden seguir, del más al menos relevante."""
    now = state["time"]
    flights = [(key, flight) for key, flight in state["missions"].items() if flight["owner"] == state["player"]
               and (flight["status"] not in FINISHED or "launched_at" in flight)]
    return sorted(flights, key=lambda item: (
        priority(item[1], now, state["warp"]), item[1]["start"] if item[1]["status"] == "scheduled" else -item[1]["start"]))


def snapshot(state, selected=None):
    """Fotogramas hasta la próxima sincronización, sin rebasar el próximo hito real."""
    flights = tracked_flights(state)
    if not flights:
        return None
    key, flight = next((item for item in flights if item[0] == selected), flights[0])
    now, warp = state["time"], state["warp"]
    until = now + HORIZON * warp
    if flight["status"] not in FINISHED:
        until = min(until, mission_boundary(flight))
        approach = arrival(flight) - SURFACE_APPROACH
        if flight["target"] == "surface" and now < approach:
            until = min(until, approach)
    until = max(now, until)
    times = [now + (until - now) * index / SAMPLES for index in range(SAMPLES + 1)] if until > now else [now]
    in_orbit = key in state["objects"]
    body = center(flight, min(now, flight.get("ended", now)))
    radius = EARTH_RADIUS_KM if body == "Earth" else 695_700 if body == "Sun" else DESTINATIONS[body].radius
    site = LAUNCH_SITES.get(flight.get("site"), LAUNCH_SITES["cabo"])
    finished = [item for item in flights if item[1]["status"] in FINISHED]
    hidden = {item[0] for item in finished[3:]} - {key}
    return {
        "id": key, "time": now, "warp": warp, "start": flight["start"],
        "frames": [camera_frame(flight, time, in_orbit=in_orbit) for time in times],
        "body": {"id": body, "radius": radius, "color": BODY_COLORS[body]},
        "site": {"lat": site[1], "lon": site[2]}, "vehicle": vehicle_shape(flight),
        "flights": [{"id": item, "name": f"{candidate['name']} · {STATUS[candidate['status']]}",
                     "active": candidate["status"] not in FINISHED}
                    for item, candidate in flights if item not in hidden],
    }
