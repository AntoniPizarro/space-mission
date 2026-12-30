from dataclasses import dataclass


@dataclass(frozen=True)
class Part:
    name: str
    programme: str
    source: str
    facts: tuple[tuple[str, str], ...]
    cost: int = 0
    points: int = 0


ELECTRON = "https://rocketlabcorp.com/launch/electron/"
VEGA = "https://www.esa.int/Enabling_Support/Space_Transportation/Launch_vehicles/Vega"
VEGA_C = "https://www.esa.int/Enabling_Support/Space_Transportation/Launch_vehicles/Vega-C"
ARIANE = "https://www.esa.int/Enabling_Support/Space_Transportation/Launch_vehicles/Ariane_6"
NASA = "https://science.nasa.gov/mission/"
SATURN = "https://www.nasa.gov/history/saturn-v/"


CORES = {
    "electron-s1": Part("Electron · primera etapa", "Rocket Lab · Electron", ELECTRON,
                        (("Posición real", "Primera etapa"), ("Motores", "9 Rutherford")), 28_000, 70),
    "vega-p80": Part("P80", "ESA · Vega", VEGA,
                     (("Posición real", "Primera etapa"), ("Tipo", "Etapa sólida de fibra de carbono")), 37_000, 82),
    "vega-c-p120c": Part("P120C", "ESA · Vega-C / Ariane 6", VEGA_C,
                         (("Posición real", "Primera etapa de Vega-C / acelerador de Ariane 6"),
                          ("Tipo", "Etapa sólida de fibra de carbono")), 45_000, 94),
    "ariane6-llpm": Part("Ariane 6 · etapa principal", "ESA · Ariane 6", ARIANE,
                          (("Posición real", "Etapa principal del cuerpo central"),
                           ("Motor", "Vulcain 2.1")), 54_000, 105),
    "saturn-v-sic": Part("Saturn V · S-IC", "NASA · Saturn V", SATURN,
                       (("Posición real", "Primera etapa"), ("Motores", "5 F-1")), 130_000, 185),
}

UPPERS = {
    "electron-s2": Part("Electron · segunda etapa", "Rocket Lab · Electron", ELECTRON,
                        (("Posición real", "Segunda etapa"), ("Motores", "1 Rutherford Vacuum")), 22_000, 42),
    "electron-kick": Part("Electron · Kick Stage", "Rocket Lab · Electron", ELECTRON,
                          (("Posición real", "Módulo tras la segunda etapa"), ("Función", "Despliegue orbital preciso")), 16_000, 34),
    "vega-z23": Part("Zefiro-23", "ESA · Vega", VEGA,
                     (("Posición real", "Segunda etapa"), ("Tipo", "Etapa sólida")), 19_000, 37),
    "vega-z9": Part("Zefiro-9", "ESA · Vega / Vega-C", VEGA_C,
                    (("Posición real", "Tercera etapa"), ("Tipo", "Etapa sólida usada en ambos programas")), 21_000, 41),
    "vega-avum": Part("AVUM", "ESA · Vega", VEGA,
                      (("Posición real", "Cuarta etapa"), ("Reencendido", "Sí")), 25_000, 48),
    "vega-c-z40": Part("Zefiro-40", "ESA · Vega-C", VEGA_C,
                        (("Posición real", "Segunda etapa"), ("Tipo", "Etapa sólida")), 27_000, 53),
    "vega-c-avum-plus": Part("AVUM+", "ESA · Vega-C", VEGA_C,
                             (("Posición real", "Etapa superior"), ("Reencendido", "Sí")), 32_000, 62),
    "ariane6-ulpm": Part("Ariane 6 · etapa superior", "ESA · Ariane 6", ARIANE,
                          (("Motor", "Vinci"), ("Reencendido", "Sí")), 39_000, 72),
    "saturn-v-sivb": Part("Saturn V · S-IVB", "NASA · Saturn V", SATURN,
                        (("Posición real", "Tercera etapa"), ("Motor", "J-2")), 75_000, 115),
}


def spacecraft(name, mission, launched, role, points, *, source=None, extra=()):
    return Part(name, "NASA", source or NASA + mission + "/",
                (("Lanzamiento real", launched), ("Misión original", role), *extra), points=points)


PAYLOADS = {
    "capstone": spacecraft("CAPSTONE", "capstone", "28/06/2022", "Navegación en órbita lunar", 8,
                            source="https://www.nasa.gov/mission/capstone/", extra=(("Formato", "CubeSat 12U"),)),
    "tess": spacecraft("TESS", "tess", "18/04/2018", "Búsqueda de exoplanetas", 15),
    "hubble": spacecraft("Hubble", "hubble", "24/04/1990", "Observatorio astronómico", 38),
    "webb": spacecraft("James Webb", "webb", "25/12/2021", "Astronomía infrarroja", 42),
    "spitzer": spacecraft("Spitzer", "spitzer", "25/08/2003", "Astronomía infrarroja", 18),
    "kepler": spacecraft("Kepler", "kepler", "07/03/2009", "Búsqueda de exoplanetas", 22),
    "chandra": spacecraft("Chandra", "chandra", "23/07/1999", "Astronomía de rayos X", 41),
    "fermi": spacecraft("Fermi", "fermi", "11/06/2008", "Astronomía de rayos gamma", 35),
    "swift": spacecraft("Neil Gehrels Swift", "swift", "20/11/2004", "Estallidos de rayos gamma", 23),
    "ixpe": spacecraft("IXPE", "ixpe", "09/12/2021", "Polarimetría de rayos X", 13),
    "nustar": spacecraft("NuSTAR", "nustar", "13/06/2012", "Astronomía de rayos X duros", 14),
    "aura": spacecraft("Aura", "aura", "15/07/2004", "Química de la atmósfera terrestre", 30),
    "aqua": spacecraft("Aqua", "aqua", "04/05/2002", "Ciclo del agua de la Tierra", 32),
    "terra": spacecraft("Terra", "terra", "18/12/1999", "Observación de la Tierra", 34),
    "pace": spacecraft("PACE", "pace", "08/02/2024", "Color del océano y aerosoles", 26),
    "icesat-2": spacecraft("ICESat-2", "icesat-2", "15/09/2018", "Altimetría del hielo terrestre", 24),
    "voyager-1": spacecraft("Voyager 1", "voyager/voyager-1", "05/09/1977", "Júpiter y Saturno", 19),
    "voyager-2": spacecraft("Voyager 2", "voyager/voyager-2", "20/08/1977", "Planetas gigantes", 19),
    "new-horizons": spacecraft("New Horizons", "new-horizons", "19/01/2006", "Plutón y cinturón de Kuiper", 14),
    "juno": spacecraft("Juno", "juno", "05/08/2011", "Observación de Júpiter", 33),
    "psyche": spacecraft("Psyche", "psyche", "13/10/2023", "Observación del asteroide Psique", 31),
    "europa-clipper": spacecraft("Europa Clipper", "europa-clipper", "14/10/2024", "Sobrevuelos de Europa", 43),
    "maven": spacecraft("MAVEN", "maven", "18/11/2013", "Atmósfera de Marte", 27),
    "osiris-rex": spacecraft("OSIRIS-REx", "osiris-rex", "08/09/2016", "Retorno de muestras de Bennu", 29),
    "survey-relay": Part("Cartógrafo y enlace", "Módulo de juego", "", (("Equipo", "Cámara y antena"),), 8000, 18),
    "surface-probe": Part("Sonda de superficie", "Módulo de juego", "", (("Equipo", "Módulo de descenso"),), 12000, 25),
}

NO_UPPER = "ninguna"
LAUNCHER_SLOTS = (
    ("etapa", "upper", "Etapa superior", UPPERS),
    ("propulsor", "core", "Primera etapa", CORES),
)

# Envolventes de juego de las cofias asociadas a cada primera etapa: kg, diámetro y altura útiles.
FAIRINGS = {
    "electron-s1": (300, 1.05, 2.0), "vega-p80": (1500, 2.25, 3.8),
    "vega-c-p120c": (2300, 2.60, 4.7), "ariane6-llpm": (10500, 4.50, 8.0),
    "saturn-v-sic": (45000, 6.50, 10.0),
}
UPPER_MASS_LIMITS = {
    "electron-s2": 300, "electron-kick": 200, "vega-z23": 1300, "vega-z9": 1500,
    "vega-avum": 1600, "vega-c-z40": 2600, "vega-c-avum-plus": 2300,
    "ariane6-ulpm": 11000, "saturn-v-sivb": 45000,
}


def launcher_limits(design):
    mass, diameter, height = FAIRINGS[design["core"]]
    return {"mass": min(mass, UPPER_MASS_LIMITS.get(design["upper"], mass)),
            "diameter": diameter, "height": height}


def current_design(design):
    return all(design.get(key) in parts or (key == "upper" and design.get(key) == NO_UPPER)
               for _, key, _, parts in LAUNCHER_SLOTS) and ("payload" not in design or design["payload"] in PAYLOADS)
