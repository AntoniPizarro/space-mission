"""Evalúa la utilidad con situaciones del motor. --model añade Ollama solo como diagnóstico."""
import argparse
from collections import Counter
from http.client import HTTPException
from random import Random
from statistics import median
from time import perf_counter

import config
from service.agency import BOT_PROFILES, CONTRACTS, PLAYER, action, advance, initial_state
from service.bot_decisions import choose_by_utility, choose_with_ollama

SITUATIONS = ("sin rival", "rival antes", "rival después", "poca caja", "poca caja, rival antes", "alianza")


def scenario(bot, situation, random):
    """Return the context and options the engine would offer, with varied figures."""
    _, _, contract, interval = BOT_PROFILES[bot]
    orbital = CONTRACTS[contract][1] == "orbital"
    state = initial_state()
    for key in BOT_PROFILES:
        if key != bot:
            state["agencies"][key]["next_turn"] = interval + 1
    agency = state["agencies"][bot]
    if situation.startswith("poca caja"):
        agency["balance"] = random.randint(64_000, 72_000) if orbital else random.randint(41_000, 48_000)
    else:
        agency["balance"] = random.randint(150_000, 900_000)
    if situation == "alianza":
        agency["alliance"] = PLAYER
    captured = {}

    def capture(actor, _scope, context, options, _default):
        if actor == bot:
            captured.update(context=context, options=options)
        return "esperar", "evaluación"

    lead = random.randint(60, 600)
    advance(state, interval - lead, decide=capture)
    if situation.endswith(("rival antes", "rival después")):
        ahead = situation.endswith("antes")
        action(state, "design", {
            "nombre": "Rival", "propulsor": "electron-s1", "etapa": "electron-s2", "carga": "capstone",
        })
        action(state, "contract", {"contrato": contract})
        blueprint = next(iter(state["agencies"][PLAYER]["designs"]))
        action(state, "manufacture", {"id": blueprint})
        action(state, "launch", {
            "nombre": "Rival", "vehiculo": blueprint,
            "objetivo": "orbital" if orbital else "suborbital", "contrato": contract,
            "espera": str(0 if ahead else random.randint(15, 300)), "altitud": "500", "zona": "cabo",
            "inclinacion": "40", "nodo": "0", "fase": "180", "horas": "1" if ahead else "3",
        })
    advance(state, lead, decide=capture)
    return captured["context"], captured["options"]


def payoff(options, choice):
    """Strategic result relative to waiting, assuming the scheduled rival succeeds."""
    if choice == "esperar":
        return 0
    option = options[choice]
    return -option["launch"] if option["rival_ahead"] else option["gain_vs_waiting_if_won"]


def ask(bot, model, context, options):
    start = perf_counter()
    try:
        answer = (choose_with_ollama(model, context, options) if model
                  else choose_by_utility(bot, context["segundos_simulados_actuales"], options))
    except (HTTPException, OSError, ValueError) as error:
        answer = error
    return answer, perf_counter() - start


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", help="modelo Ollama para el diagnóstico independiente")
    parser.add_argument("--rounds", type=int, default=5, help="casos distintos por bot y situación")
    parser.add_argument("--seed", type=int, default=1, help="semilla de los casos, no del modelo")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("--rounds debe ser al menos 1")

    random = Random(args.seed)
    if args.model:
        config.validate_port("OLLAMA_PORT", config.OLLAMA_PORT)
    print(f"{args.model or 'Utilidad determinista'} · semilla {args.seed}", flush=True)

    times, errors, totals = [], Counter(), Counter()
    for bot in BOT_PROFILES:
        for situation in SITUATIONS:
            right, answers = 0, Counter()
            for _ in range(args.rounds):
                context, options = scenario(bot, situation, random)
                answer, elapsed = ask(bot, args.model, context, options)
                times.append(elapsed)
                if isinstance(answer, Exception):
                    errors[type(answer).__name__] += 1
                    answers["error"] += 1
                    continue
                answers[answer] += 1
                best = max(payoff(options, option) for option in options)
                kind = "esperar" if best == 0 else "competir"
                correct = payoff(options, answer) == best
                right += correct
                totals[kind, correct] += 1
            print(f"{bot:10} {situation:23} {right}/{args.rounds} · {dict(answers)}", flush=True)

    for kind in ("competir", "esperar"):
        good = totals[kind, True]
        print(f"Convenía {kind}: {good}/{good + totals[kind, False]} aciertos")
    times.sort()
    print(f"Respuestas no válidas o tardías: {sum(errors.values())}/{len(times)} {dict(errors)}")
    print(f"Latencia de decisión (no incluye simulación): mediana {median(times)*1000:.3f} ms"
          f" · p95 {times[int((len(times) - 1) * .95)]*1000:.3f} ms")


if __name__ == "__main__":
    main()
