import json
import logging
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection, HTTPException
from threading import Lock

import config

LOGGER = logging.getLogger(__name__)
SYSTEM = (
    "Diriges una agencia espacial en un juego y decides qué hacer en este turno. "
    "Los datos ya están calculados. Compara costes, beneficios, plazo y rivales de cada opción "
    "y elige la que más convenga a tu agencia. "
    'Responde solo con JSON: {"choice": "<id de la opción>"}.'
)


def credits(value):
    return f"{value:+,.0f}".replace(",", " ") + " §"


def duration(seconds):
    return f"{seconds / 3600:.1f} h" if seconds >= 5400 else f"{seconds / 60:.0f} min"


def describe_flight(option, now):
    rival = "ninguno con vuelo programado"
    if option["rival_finish"] is not None:
        gap = abs(option["rival_finish"] - now - option["seconds"])
        order = "antes" if option["rival_ahead"] else "después"
        rival = f"terminará {duration(gap)} {order} que este vuelo"
    text = (
        f"volar durante {duration(option['seconds'])}. Rival: {rival}. "
        f"Si cobra: {credits(option['net_if_won'])}. Si no cobra: {credits(option['net_without_prize'])}. "
        f"Capital restante: {option['reserve']} §. Plazo: quedan {duration(option['deadline'] - now)}."
    )
    if option["other_possible_prizes"]:
        text += f" Otros premios posibles: {credits(option['other_possible_prizes'])}."
    return text


def decision_prompt(context, options):
    """Summarize the evaluated options; a small model ignores rivals in the raw metrics."""
    groups = {}
    for key, option in options.items():
        if key == "esperar":
            cost = credits(-option["gasto_fijo_hasta_turno_siguiente"])
            text = f"no competir este turno. Resultado: {cost} de gastos fijos."
        else:
            text = describe_flight(option, context["segundos_simulados_actuales"])
        groups.setdefault(text, []).append(key)
    return "\n".join([
        f"Contrato: {context['contrato']}. Lo cobra solo la primera agencia que termina.",
        f"Estrategia: {context['estrategia']}. Capital: {context['capital']} §.",
        "Opciones:",
        *(f"- {' o '.join(keys)}: {text}" for text, keys in groups.items()),
    ])


def choose_with_ollama(model, context, options):
    schema = {
        "type": "object",
        "properties": {"choice": {"type": "string", "enum": list(options)}},
        "required": ["choice"],
        "additionalProperties": False,
    }
    body = json.dumps({
        "model": model, "system": SYSTEM, "stream": False, "format": schema,
        # Reasoning would use up num_predict before the model answers.
        "think": False,
        "prompt": decision_prompt(context, options),
        "options": config.OLLAMA_OPTIONS,
    }).encode("utf-8")
    connection = HTTPConnection("127.0.0.1", config.OLLAMA_PORT, timeout=config.OLLAMA_TIMEOUT)
    try:
        connection.request("POST", "/api/generate", body, {"Content-Type": "application/json"})
        with connection.getresponse() as response:
            if response.status != 200:
                raise ValueError(f"Ollama respondió HTTP {response.status}.")
            envelope = json.loads(response.read(65536))
    finally:
        connection.close()
    if not isinstance(envelope, dict) or not isinstance(envelope.get("response"), str):
        raise ValueError("Ollama no devolvió una respuesta de texto.")
    decision = json.loads(envelope["response"])
    if not isinstance(decision, dict) or decision.keys() != {"choice"}:
        raise ValueError("Respuesta de decisión no válida.")
    choice = decision["choice"]
    if not isinstance(choice, str) or choice not in options:
        raise ValueError("Ollama eligió una opción no ofrecida.")
    return choice


class OllamaDecisions:
    def __init__(self, model):
        config.validate_port("OLLAMA_PORT", config.OLLAMA_PORT)
        self.model = model
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ollama-decisions")
        self.pending = {}
        self.lock = Lock()

    def __call__(self, actor, scope, context, options, default):
        """Return None to defer once; never wait for inference on the game thread."""
        with self.lock:
            if actor not in self.pending:
                future = self.pool.submit(choose_with_ollama, self.model, context, options)
                self.pending[actor] = (scope, future)
                return None, "Ollama · consulta iniciada"
            previous_scope, future = self.pending[actor]
            if not future.done():
                self.pending[actor] = (None, future)
                return default, "reglas · respuesta no disponible a tiempo"
            del self.pending[actor]
            try:
                choice = future.result()
            except (HTTPException, OSError, ValueError) as error:
                LOGGER.warning("No se pudo consultar Ollama para %s: %s", actor, error)
                return default, "reglas · consulta fallida"
            if previous_scope != scope or choice not in options:
                return default, "reglas · respuesta obsoleta u opción ya no viable"
            return choice, "Ollama"
