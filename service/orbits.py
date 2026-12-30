from dataclasses import dataclass
from math import cos, radians, sin, sqrt, tau

EARTH_RADIUS_KM = 6371
EARTH_MU = 398600.4418
COLLISION_KM = 0.1
WARNING_KM = 5


@dataclass(frozen=True)
class Orbit:
    altitude: float
    inclination: float
    node: float
    phase: float
    epoch: float
    body: str = "Earth"
    body_radius: float = EARTH_RADIUS_KM
    mu: float = EARTH_MU

    @property
    def radius(self):
        return self.body_radius + self.altitude

    @property
    def speed(self):
        return sqrt(self.mu / self.radius)

    @property
    def period(self):
        return tau * self.radius / self.speed

    def position(self, time):
        u = radians(self.phase) + tau * ((time - self.epoch) % self.period) / self.period
        x, y = self.radius * cos(u), self.radius * sin(u)
        node, tilt = radians(self.node), radians(self.inclination)
        return (
            x * cos(node) - y * cos(tilt) * sin(node),
            x * sin(node) + y * cos(tilt) * cos(node),
            y * sin(tilt),
        )


def first_approach(a: Orbit, b: Orbit, start: float, end: float, limit: float):
    """Find the first sampled entry, pruning intervals that cannot reach the limit."""
    if a.body != b.body or start > end or abs(a.radius - b.radius) > limit:
        return None

    def separation(time):
        return sqrt(sum((x - y) ** 2 for x, y in zip(a.position(time), b.position(time))))

    speed_bound = a.speed + b.speed
    if (a.altitude, a.inclination, a.node) == (b.altitude, b.inclination, b.node):
        distance = separation(start)
        return (start, distance) if distance <= limit else None

    left = separation(start)
    if left <= limit:
        return start, left
    if start == end:
        return None

    def search(lo, hi, dlo, dhi):
        if max(dlo, dhi) - speed_bound * (hi - lo) > limit:
            return None
        mid = (lo + hi) / 2
        dmid = separation(mid)
        if hi - lo <= 0.002 or mid in (lo, hi):
            if dmid <= limit:
                return mid, dmid
            return (hi, dhi) if dhi <= limit else None
        return search(lo, mid, dlo, dmid) or search(mid, hi, dmid, dhi)

    return search(start, end, left, separation(end))
