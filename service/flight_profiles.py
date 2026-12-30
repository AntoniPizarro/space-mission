from dataclasses import dataclass
from math import pi, sqrt

from service.orbits import EARTH_MU, EARTH_RADIUS_KM

SOLAR_MU = 132_712_440_018
AU_KM = 149_597_871
EARTH_SOI_KM = 924_000
TARGETS = {
    "suborbital": "Vuelo suborbital", "orbital": "Inserción orbital terrestre",
    "transfer": "Cambiar de órbita terrestre", "escape": "Escapar a órbita solar",
    "visit": "Entrar en órbita de otro cuerpo", "surface": "Posar una sonda",
}


@dataclass(frozen=True)
class Destination:
    name: str
    radius: float
    mu: float
    distance: float
    parent: str = "Sun"
    local_distance: float = 0


# Radios de órbita de referencia, no efemérides del visor.
DESTINATIONS = {
    "Moon": Destination("Luna", 1737.4, 4902.8, 384_400, "Earth"),
    "Venus": Destination("Venus", 6051.8, 324_859, .723 * AU_KM),
    "Mars": Destination("Marte", 3389.5, 42_828, 1.524 * AU_KM),
    "Phobos": Destination("Fobos", 11.1, .000711, 1.524 * AU_KM, "Mars", 9376),
    "Europa": Destination("Europa", 1561, 3202.7, 5.2 * AU_KM, "Jupiter", 671_100),
    "Ceres": Destination("Ceres · asteroide y planeta enano", 469.7, 62.63, 2.77 * AU_KM),
    "Halley": Destination("Halley · cometa (encuentro idealizado)", 5.5, .000015, .586 * AU_KM),
}


def map_body(body):
    return {"Moon": "301", "Phobos": "401", "Europa": "502"}.get(body, body)


def half_transfer_period(first_radius, second_radius, mu):
    axis = (first_radius + second_radius) / 2
    return pi * sqrt(axis ** 3 / mu)


def transfer_delta_v(first_radius, second_radius, mu):
    axis = (first_radius + second_radius) / 2
    return sum(abs(sqrt(mu * (2 / radius - 1 / axis)) - sqrt(mu / radius))
               for radius in (first_radius, second_radius))


def earth_transfer(first_altitude, second_altitude):
    a, b = EARTH_RADIUS_KM + first_altitude, EARTH_RADIUS_KM + second_altitude
    return {"seconds": 0 if a == b else half_transfer_period(a, b, EARTH_MU),
            "delta_v": transfer_delta_v(a, b, EARTH_MU)}


def travel_profile(target, altitude, destination=None):
    parking = EARTH_RADIUS_KM + 250
    if target == "transfer":
        estimate = earth_transfer(250, altitude)
        return "Earth", estimate["seconds"], estimate["delta_v"]
    if target == "escape":
        return "Sun", half_transfer_period(parking, EARTH_SOI_KM, EARTH_MU), sqrt(2 * EARTH_MU / parking) - sqrt(EARTH_MU / parking)
    body = DESTINATIONS[destination]
    if body.parent == "Earth":
        seconds = half_transfer_period(parking, body.distance, EARTH_MU)
        delta_v = transfer_delta_v(parking, body.distance, EARTH_MU)
    else:
        seconds = half_transfer_period(AU_KM, body.distance, SOLAR_MU)
        delta_v = transfer_delta_v(AU_KM, body.distance, SOLAR_MU) + 3.2
        if body.local_distance:
            parking_radius, primary_mu = {"Mars": (3639.5, 42_828), "Jupiter": (75_000, 126_686_534)}[body.parent]
            seconds += half_transfer_period(parking_radius, body.local_distance, primary_mu)
            # Llegada directa a la luna: no se frena primero en una órbita baja del planeta.
            approach = body.radius + (altitude or 250)
            delta_v += (sqrt(2) - 1) * sqrt(body.mu / approach)
    if target == "surface":
        seconds += 3600
        delta_v += sqrt(2 * body.mu / body.radius)
    return destination, seconds, delta_v
