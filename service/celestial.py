import json
from datetime import datetime
from functools import lru_cache
from math import cos, radians, sin, sqrt, tau
from pathlib import Path

import astronomy


AU_KM = 149_597_870.7
DWARF_EPOCH_TT = 2461200.5 - 2451545.0
PLANETS = {
    "Sun": ("Sol", 695700, "#ffb449"),
    "Mercury": ("Mercurio", 2440, "#b1a49b"),
    "Venus": ("Venus", 6052, "#dfb16e"),
    "Earth": ("Tierra", 6371, "#64aaff"),
    "Mars": ("Marte", 3390, "#dc8960"),
    "Jupiter": ("Júpiter", 69911, "#d7ab8e"),
    "Saturn": ("Saturno", 58232, "#e1c18a"),
    "Uranus": ("Urano", 25362, "#83d7d3"),
    "Neptune": ("Neptuno", 24622, "#778cff"),
    "Pluto": ("Plutón", 1188, "#c8a9a0"),
}
DWARFS = {
    # JPL SBDB, osculating ecliptic elements at JD 2461200.5 TDB.
    # name, radius (km), color, a (AU), e, periapsis, anomaly, inclination, node, period (days)
    "Ceres": ("Ceres", 470, "#a9a3a0", 2.765553, .079692, 73.29421, 274.41935, 10.58803, 80.24863, 1679.85312),
    "Haumea": ("Haumea", 780, "#d3d9df", 43.06029, .194443, 240.69055, 223.21041, 28.20847, 121.78606, 103208.11734),
    "Makemake": ("Makemake", 715, "#c99681", 45.57093, .158889, 297.09227, 169.93800, 29.02786, 79.29483, 112364.80688),
    "Eris": ("Eris", 1163, "#e1d7d4", 67.93395, .438239, 150.79492, 211.77443, 43.92583, 36.00477, 204516.66294),
}
NAMES = {"301": "Luna", "401": "Fobos", "402": "Deimos", "501": "Ío", "503": "Ganímedes",
         "504": "Calisto", "606": "Titán", "602": "Encélado", "801": "Tritón", "901": "Caronte"}
POLES = {"Saturn": (40.59, 83.54), "Uranus": (257.31, -15.18), "Neptune": (299.36, 43.46),
         "Pluto": (132.99, -6.16)}
OBLIQUITY = radians(23.4392911)


def epoch_days(value):
    day, fraction = value.split(".")
    return (datetime.fromisoformat(day) - datetime(2000, 1, 1, 12)).total_seconds() / 86400 + float("." + fraction)


with Path(__file__).with_name("celestial_catalog.json").open(encoding="utf-8") as file:
    MOONS = {code: (parent, name, frame, epoch_days(epoch), *elements)
             for code, (parent, name, frame, epoch, *elements) in json.load(file).items()}


def ellipse(days, axis, e, peri, anomaly, tilt, node, period, apsis=0, precession=0):
    mean = radians(anomaly) + tau * (days % period) / period
    eccentric = mean
    for _ in range(10):
        correction = (eccentric - e * sin(eccentric) - mean) / (1 - e * cos(eccentric))
        eccentric -= correction
        if abs(correction) < 1e-12:
            break
    def angle(value, years):
        cycle = years * 365.25
        return radians(value) + (tau * (days % cycle) / cycle if cycle else 0)

    w, i, n = angle(peri, apsis), radians(tilt), angle(node, precession)
    x, y = axis * (cos(eccentric) - e), axis * sqrt(1 - e * e) * sin(eccentric)
    p, q = x * cos(w) - y * sin(w), x * sin(w) + y * cos(w)
    return p * cos(n) - q * cos(i) * sin(n), p * sin(n) + q * cos(i) * cos(n), q * sin(i)


def equatorial(vector):
    x, y, z = vector
    return x, y * cos(OBLIQUITY) - z * sin(OBLIQUITY), y * sin(OBLIQUITY) + z * cos(OBLIQUITY)


def pole_frame(vector, ra, dec):
    x, y, z = vector
    a, d = radians(ra), radians(dec)
    return (-x * sin(a) - y * sin(d) * cos(a) + z * cos(d) * cos(a),
            x * cos(a) - y * sin(d) * sin(a) + z * cos(d) * sin(a),
            y * cos(d) + z * sin(d))


def km(vector):
    return vector.x * AU_KM, vector.y * AU_KM, vector.z * AU_KM


@lru_cache(maxsize=32)
def bodies(instant):
    time = astronomy.Time.Parse(instant.strftime("%Y-%m-%dT%H:%M:%SZ"))
    result = []
    for ident, (name, radius, color) in PLANETS.items():
        position = km(astronomy.HelioVector(astronomy.Body[ident], time))
        kind = "Estrella" if ident == "Sun" else "Planeta enano" if ident == "Pluto" else "Planeta"
        result.append(dict(id=ident, name=name, kind=kind, parent=None if ident == "Sun" else "Sun",
                           radius=radius, color=color, position=position, model="Astronomy Engine"))
    for ident, (name, radius, color, axis, *elements) in DWARFS.items():
        position = equatorial(ellipse(time.tt - DWARF_EPOCH_TT, axis * AU_KM, *elements))
        result.append(dict(id=ident, name=name, kind="Planeta enano", parent="Sun", radius=radius,
                           color=color, position=position, model="Órbita osculante JPL SBDB (aproximada)"))
    galilean = astronomy.JupiterMoons(time)
    precise = {"301": astronomy.GeoMoon(time), "501": galilean.io, "502": galilean.europa,
               "503": galilean.ganymede, "504": galilean.callisto}
    for ident, (parent, name, frame, epoch, axis, e, peri, mean, tilt, node, period, apsis, precession, ra, dec) in MOONS.items():
        if ident in precise:
            position, model = km(precise[ident]), "Astronomy Engine"
        else:
            position = ellipse(time.tt - epoch, axis, e, peri, mean, tilt, node, period, apsis or 0, precession or 0)
            if frame == "ecliptic":
                position = equatorial(position)
            else:
                position = pole_frame(position, *(POLES[parent] if frame == "equatorial" else (ra, dec)))
            model = "Elementos medios JPL (aproximados)"
        result.append(dict(id=ident, name=NAMES.get(ident, name), kind="Satélite natural", parent=parent,
                           color="#d5ddf3", period=period, position=position, model=model))
    return result, astronomy.SiderealTime(time) * 15
