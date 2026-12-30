from pathlib import Path

LOCAL_HOST = "127.0.0.1"
SITE_TITLE = "Space Mission"
WEB_PORT = 5000
API_PORT = 5500
GAME_DATABASE = Path(__file__).resolve().parents[1] / "instance" / "agency.sqlite3"
SQLITE_BUSY_TIMEOUT = 5  # segundos
CLOCK_IDLE_TIMEOUT = 5  # segundos reales sin sincronización

# La primera agencia es gratuita. Al expandirse, la agencia al mando financia
# STARTING_CAPITAL: FOUNDING_COST se consume y el resto pasa a la nueva.
STARTING_CAPITAL = 500_000
FOUNDING_COST = 250_000
LAUNCH_FEE = 3_000  # Por vuelo con lanzador y carga separados.

# Nombre, latitud, longitud y horas simuladas entre despegues (cadencia de juego).
LAUNCH_SITES = {
    "cabo": ("Cabo Cañaveral", 28.56, -80.58, 4),
    "kourou": ("Centro Espacial Guayanés", 5.24, -52.77, 6),
    "mahia": ("Māhia · Launch Complex 1", -39.26, 177.86, 3),
    "vandenberg": ("Vandenberg", 34.74, -120.57, 5),
}
# El precio de un objeto en venta se reduce a la mitad con cada uno de estos periodos.
RESALE_AGE_HALF_LIFE_DAYS = 90
RESALE_USE_HALF_LIFE_HOURS = 168
RESALE_FLOOR = 0.1

# Solo para el evaluador de modelos; la simulación no usa Ollama.
OLLAMA_PORT = 11434
OLLAMA_TIMEOUT = 20
# Una temperatura más alta aumenta los errores de criterio; con 0 casi siempre repite la misma decisión.
OLLAMA_OPTIONS = {"temperature": 0.3, "num_predict": 32, "num_ctx": 2048}


def validate_port(setting: str, port: int) -> int:
    if type(port) is not int or not 1 <= port <= 65535:
        raise SystemExit(f"config.{setting} debe ser un puerto entero entre 1 y 65535.")
    return port