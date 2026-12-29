from typing import NamedTuple

from service.parts import CORES, PAYLOADS, UPPERS, Part


class Category(NamedTuple):
    label: str
    parts: tuple[Part, ...]


CATEGORIES = {
    "primeras-etapas": Category("Primeras etapas", tuple(CORES.values())),
    "etapas-superiores": Category("Etapas superiores", tuple(UPPERS.values())),
    "cargas-utiles": Category("Cargas útiles", tuple(PAYLOADS.values())),
}

ALL_PARTS = tuple(part for category in CATEGORIES.values() for part in category.parts)
