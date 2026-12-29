"""Evalúa el modelo de los bots con situaciones del motor. Necesita Ollama en marcha.

python -m tools.evaluate_bots --model space-mission-bot:latest --rounds 10
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from random import Random
from statistics import median
from time import perf_counter

import config
from service.agency import BOT_PROFILES, CONTRACTS, PLAYER, action, advance, initial_state
from service.bot_decisions import choose_with_ollama

SITUATIONS = ("sin rival", "rival antes", "rival después", "poca caja", "poca caja, rival antes", "alianza")


def scenario(bot, situation, random):
    """Return the context and options the engine would offer, with varied figures."""
    _, _, contract, interval = BOT_PROFILES[bot]
    orbital = CONTRACTS[contract][1] == "orbital"
    state = initial_state()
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
        action(state, "launch", {
            "nombre": "Rival", "vehiculo": next(iter(state["agencies"][PLAYER]["designs"])),
            "objetivo": "orbital" if orbital else "suborbital", "contrato": contract,
            "espera": str(0 if ahead else random.randint(15, 300)), "altitud": "500",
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


def ask(model, case):
    start = perf_counter()
    try:
        answer = choose_with_ollama(model, *case)
    except (HTTPException, OSError, ValueError) as error:
        answer = error
    return answer, perf_counter() - start


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default=config.OLLAMA_MODEL or "space-mission-bot:latest")
    parser.add_argument("--rounds", type=int, default=5, help="casos distintos por bot y situación")
    parser.add_argument("--seed", type=int, default=1, help="semilla de los casos, no del modelo")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("--rounds debe ser al menos 1")

    random = Random(args.seed)
    print(f"{args.model} · {config.OLLAMA_OPTIONS} · límite {config.OLLAMA_TIMEOUT} s", flush=True)
    answer, elapsed = ask(args.model, scenario("aurora", "sin rival", random))
    print(f"Primera consulta (incluye la carga si no estaba en memoria): {elapsed:.1f} s · {answer}", flush=True)

    times, errors, totals = [], Counter(), Counter()
    for bot in BOT_PROFILES:
        for situation in SITUATIONS:
            right, answers = 0, Counter()
            for _ in range(args.rounds):
                context, options = scenario(bot, situation, random)
                answer, elapsed = ask(args.model, (context, options))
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
    print(f"Latencia: mediana {median(times):.1f} s · p95 {times[int((len(times) - 1) * .95)]:.1f} s · máx. {times[-1]:.1f} s")

    pair = [scenario(bot, "rival antes", random) for bot in BOT_PROFILES]
    with ThreadPoolExecutor(max_workers=2) as pool:
        together = list(pool.map(lambda case: ask(args.model, case), pair))
    print("Dos consultas a la vez: " + " · ".join(f"{elapsed:.1f} s ({answer})" for answer, elapsed in together))


if __name__ == "__main__":
    main()
