from math import ceil

import config
from service.orbits import COLLISION_KM, WARNING_KM, first_approach


def operating_cost(hourly, seconds):
    return hourly * seconds / 3600


def seconds_until_insolvent(capital, accrued, hourly):
    """Time until whole-credit charges take the capital below zero."""
    return (capital + 1 - accrued) * 3600 / hourly


def resale_price(cost, age_seconds, used_seconds):
    halvings = (age_seconds / (config.RESALE_AGE_HALF_LIFE_DAYS * 86400)
                + used_seconds / (config.RESALE_USE_HALF_LIFE_HOURS * 3600))
    return round(cost * max(config.RESALE_FLOOR, 0.5 ** halvings))


def contract_reward(base, allied):
    return base + (base // 10 if allied else 0)


def flight_budget(*, capital, launch, hourly, seconds, prize, eligible):
    overhead = ceil(operating_cost(hourly, seconds))
    return {
        "seconds": seconds,
        "launch": launch,
        "overhead": overhead,
        "prize": prize if eligible else 0,
        "net_if_won": (prize if eligible else 0) - launch - overhead,
        "net_without_prize": -launch - overhead,
        "net_if_waiting_same_time": -overhead,
        "gain_vs_waiting_if_won": (prize if eligible else 0) - launch,
        "reserve": capital - launch - overhead,
    }


def orbital_encounter(first, second, start, end):
    warning = first_approach(first, second, start, end, WARNING_KM)
    if warning is None:
        return None, None
    impact = first_approach(first, second, warning[0], end, COLLISION_KM)
    return warning[0], impact[0] if impact else None
