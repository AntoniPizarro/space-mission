import json
from dataclasses import dataclass
from http.client import HTTPConnection

import config

@dataclass(frozen=True)
class UtilityProfile:
    reserve: int
    time_weight: float
    margin_weight: float
    deadline_weight: float


UTILITY_PROFILES = {
    "aurora": UtilityProfile(10_000, 2.0, 0.4, 0.5),
    "meridiano": UtilityProfile(20_000, 0.5, 2.0, 1.0),
    "zenit": UtilityProfile(15_000, 1.0, 0.9, 2.0),
}


def choose_by_utility(actor, now, options):
    profile = UTILITY_PROFILES[actor]
    best, best_score = "esperar", 0
    for key in sorted(options):
        if key == "esperar":
            continue
        option = options[key]
        if (not option["affordable"] or option["reserve"] < profile.reserve
                or option["rival_ahead"] or option["net_if_won"] <= 0
                or option["encuentros_previstos"] or option["margen"] < 0):
            continue
        # Express the trade-offs in thousands of credits; cap bonuses so they
        # cannot dominate the budget or reward indefinitely long deadlines.
        slack_hours = (option["deadline"] - now - option["seconds"]) / 3600
        if slack_hours < 0:
            continue
        score = (option["net_if_won"] / 1000
                 + profile.margin_weight * min(option["margen"], 30) / 10
                 + profile.deadline_weight * min(slack_hours, 4)
                 - profile.time_weight * (option["seconds"] + option["espera_zona"]) / 3600)
        if score > best_score:
            best, best_score = key, score
    return best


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
    config.validate_port("OLLAMA_PORT", config.OLLAMA_PORT)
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
