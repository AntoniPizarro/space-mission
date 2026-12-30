from dataclasses import dataclass


@dataclass(frozen=True)
class Module:
    name: str
    mass: int
    diameter: float
    height: float
    cost: int
    capability: str = ""


MODULE_SLOTS = {
    "bus": ("Estructura", {
        "compact": Module("Plataforma compacta", 45, .55, .50, 3500),
        "standard": Module("Plataforma estándar", 160, 1.10, .95, 7500),
        "heavy": Module("Plataforma pesada", 900, 1.65, 1.80, 19000),
    }),
    "power": ("Energía", {
        "battery": Module("Baterías", 15, .30, .15, 1500),
        "solar": Module("Paneles plegables y baterías", 34, .68, .22, 3000),
    }),
    "communications": ("Comunicaciones", {
        "telemetry": Module("Antena de telemetría", 5, .25, .10, 500),
        "relay": Module("Antena de retransmisión", 24, .65, .25, 4000, "relay"),
        "resilient": Module("Retransmisor con respaldo de emergencia", 33, .72, .30, 5500, "resilient_relay"),
    }),
    "instrument": ("Instrumento", {
        "camera": Module("Cámara cartográfica", 28, .45, .30, 3800, "mapping"),
        "spectrometer": Module("Espectrómetro", 22, .40, .25, 3000, "science"),
        "wide_camera": Module("Cámara cartográfica de gran apertura", 45, 1.40, .50, 8000, "mapping"),
    }),
    "propulsion": ("Propulsión y descenso", {
        "transfer": Module("Módulo de maniobra con propelente", 90, .75, .48, 6500, "maneuver"),
        "lander": Module("Módulo de descenso con propelente", 155, .95, .80, 9500, "landing"),
    }),
}
REQUIRED_SLOTS = {"bus", "power", "communications"}
PAYLOAD_PRESETS = {
    "telemetry_probe": ("Sonda de telemetría", {"bus": "compact", "power": "battery", "communications": "telemetry"}),
    "survey_relay": ("Cartógrafo y enlace", {
        "bus": "compact", "power": "solar", "communications": "relay", "instrument": "camera",
    }),
    "surface_probe": ("Sonda científica de superficie", {
        "bus": "standard", "power": "solar", "communications": "telemetry",
        "instrument": "spectrometer", "propulsion": "lander",
    }),
}


def describe_payload(name, components):
    modules = [MODULE_SLOTS[slot][1][key] for slot, key in components.items()]
    capabilities = {module.capability for module in modules if module.capability}
    if "resilient_relay" in capabilities:
        capabilities.add("relay")
    if "landing" in capabilities:
        capabilities.add("maneuver")
    return {
        "name": name, "components": dict(components), "mass": sum(module.mass for module in modules),
        "diameter": max(module.diameter for module in modules),
        "height": round(sum(module.height for module in modules), 2),
        "cost": sum(module.cost for module in modules), "capabilities": sorted(capabilities),
    }


def catalog_payload(key):
    return describe_payload(*PAYLOAD_PRESETS[key])
