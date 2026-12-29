from secrets import compare_digest, token_urlsafe
from time import time

from flask import Flask, abort, flash, redirect, render_template, request, session, url_for

import config
from service import agency, orbital_view
from service.bot_decisions import OllamaDecisions
from service.game_store import game
from service.parts import DESIGN_SLOTS, NO_UPPER
from web_site.catalog import ALL_PARTS, CATEGORIES

app = Flask(
    __name__, template_folder="web_site/templates", static_folder="web_site/static"
)
app.config.from_mapping(
    SECRET_KEY=token_urlsafe(32),
    SESSION_COOKIE_SAMESITE="Lax",
    GAME_DATABASE=config.GAME_DATABASE,
    BOT_DECISIONS=OllamaDecisions(config.OLLAMA_MODEL) if config.OLLAMA_MODEL else None,
)

SECTIONS = {
    "control": "Control de misión", "plan": "Planificación", "vehiculos": "Vehículos",
    "personal": "Personal", "agencia": "Agencia", "acuerdos": "Acuerdos",
    "orbita": "Registro orbital", "calculos": "Calculadoras",
}


@app.template_filter("elapsed")
def elapsed(seconds):
    days, remainder = divmod(max(0, int(seconds)), 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{days} d · {hours:02}:{minutes:02}:{seconds:02}"


@app.template_filter("credits")
def credits(amount):
    return agency.money(amount)


def check_token(value):
    expected = session.get("csrf")
    if not expected or not compare_digest(value.encode(), expected.encode()):
        abort(403)


def mission_console(state, section, **extra):
    if section == "vehiculos":
        extra.update(slots=DESIGN_SLOTS, no_upper=NO_UPPER)
    if section == "plan":
        extra["orbit_snapshot"] = orbital_view.snapshot(state)
    return render_template(
        "console.html", state=agency.console_state(state), section=section, sections=SECTIONS, rules=agency,
        csrf=session.setdefault("csrf", token_urlsafe(24)), **extra,
    )


def foundation_page(terms, **extra):
    return render_template(
        "foundation.html", state={"name": "", "identity": agency.DEFAULT_IDENTITY}, rules=agency, terms=terms,
        csrf=session.setdefault("csrf", token_urlsafe(24)), **extra,
    )


@app.route("/fundar", methods=["GET", "POST"])
def foundation():
    database = app.config["GAME_DATABASE"]
    submitted = request.method == "POST"
    if submitted:
        check_token(request.form.get("csrf", ""))
    try:
        with game(database, write=submitted) as state:
            terms = agency.foundation_terms(state)
            if not submitted:
                return foundation_page(terms)
            if request.form.get("agencia_en_control", "") != terms["sponsor_id"]:
                flash("La agencia al mando cambió. Revisa los términos antes de fundar.", "error")
                return redirect(url_for("foundation"), code=303)
            agency.found_agency(state, request.form)
    except agency.AgencyError as error:
        return foundation_page(terms, draft=request.form, error=str(error)), 400
    flash("Agencia fundada. Tu centro de control está listo.", "success")
    return redirect(url_for("console", section="control"), code=303)


@app.post("/agencia/cambiar")
def switch_agency():
    check_token(request.form.get("csrf", ""))
    try:
        with game(app.config["GAME_DATABASE"], write=True) as state:
            if request.form.get("agencia_en_control") != state["player"]:
                raise agency.AgencyError("La agencia al mando cambió. Revisa tu selección.")
            agency.switch_agency(state, request.form.get("destino"))
            flash(f"Ahora diriges {state['agencies'][state['player']]['name']}.", "success")
    except agency.AgencyError as error:
        flash(str(error), "error")
    return redirect(url_for("console", section="agencia"), code=303)


@app.get("/site")
def home():
    return config.SITE_TITLE


@app.get("/")
def index():
    if "category" in request.args:
        return catalog()
    return console("control")


@app.get("/agencia/<section>")
def console(section):
    if section not in SECTIONS:
        abort(404)
    with game(app.config["GAME_DATABASE"]) as state:
        if agency.must_found(state):
            return redirect(url_for("foundation"))
        if section == "calculos" and request.args:
            try:
                hours = agency.number(request.args, "horas", 1, 168, int)
                result = agency.compare_objects(state, request.args.get("primero"), request.args.get("segundo"), hours)
            except agency.AgencyError as error:
                return mission_console(state, section, draft=request.args, error=str(error)), 400
            return mission_console(state, section, draft=request.args, comparison=result)
        return mission_console(state, section)


@app.get("/catalogo")
def catalog():
    with game(app.config["GAME_DATABASE"]) as state:
        if agency.must_found(state):
            return redirect(url_for("foundation"))
    category = request.args.get("category")
    if category is not None and category not in CATEGORIES:
        abort(400, description="La categoría del catálogo no existe.")

    return render_template(
        "index.html",
        title=config.SITE_TITLE,
        categories=CATEGORIES,
        current_category=category,
        parts=ALL_PARTS if category is None else CATEGORIES[category].parts,
    )


@app.post("/orden/<kind>")
def order(kind):
    check_token(request.form.get("csrf", ""))
    section = request.form.get("seccion", "control")
    if section not in SECTIONS:
        abort(400)
    try:
        with game(app.config["GAME_DATABASE"], write=True) as state:
            if agency.must_found(state):
                abort(409, description="Funda tu agencia antes de emitir órdenes.")
            actor = state["player"]
            if request.form.get("agencia_en_control") != actor:
                flash("La orden no se aplicó: la agencia al mando cambió.", "error")
                return redirect(url_for("console", section=section), code=303)
            agency.sync_clock(state, time(), decide=app.config["BOT_DECISIONS"])
            if agency.must_found(state):
                return redirect(url_for("foundation"), code=303)
            if state["player"] != actor:
                flash("La orden no se aplicó: tu agencia quebró y otra tomó el mando.", "error")
                return redirect(url_for("console", section=section), code=303)
            if kind == "preview":
                plan = agency.flight_plan(state, request.form, preview=True)
                return mission_console(
                    state, "plan", draft=request.form, preview=plan,
                    encounters=agency.forecast(state, plan),
                    budget=agency.flight_evaluation(state, plan),
                )
            agency.action(state, kind, request.form)
            if kind == "identity":
                flash("Identidad actualizada.", "success")
    except agency.AgencyError as error:
        if kind in {"preview", "launch"}:
            with game(app.config["GAME_DATABASE"]) as state:
                return mission_console(state, "plan", draft=request.form, error=str(error)), 400
        if kind == "identity":
            with game(app.config["GAME_DATABASE"]) as state:
                return mission_console(state, "agencia", draft=request.form, error=str(error)), 400
        if kind == "design":
            with game(app.config["GAME_DATABASE"]) as state:
                return mission_console(state, "vehiculos", draft=request.form, error=str(error)), 400
        flash(str(error), "error")
    return redirect(url_for("console", section=section), code=303)


@app.post("/reloj")
def clock():
    check_token(request.headers.get("X-Agency-Token", ""))
    section = request.args.get("seccion")
    if section not in SECTIONS:
        abort(400)
    with game(app.config["GAME_DATABASE"], write=True) as state:
        if agency.must_found(state):
            abort(409, description="Funda tu agencia antes de avanzar el reloj.")
        actor = state["player"]
        if request.headers.get("X-Agency-Context") != actor:
            abort(409, description="La agencia al mando cambió.")
        agency.sync_clock(state, time(), decide=app.config["BOT_DECISIONS"])
        if agency.must_found(state):
            return "La agencia ha quebrado.", 409
        if state["player"] != actor:
            flash("Tu agencia quebró. Ahora diriges otra agencia de tu cartera.", "error")
            return "La agencia al mando cambió.", 409
    context = {"state": agency.console_state(state), "section": section,
               "rules": agency, "csrf": session["csrf"]}
    response = {
        "clock": render_template("_telemetry.html", panel="clock", **context),
        "telemetry": render_template("_telemetry.html", panel=section, **context),
    }
    if section == "plan":
        response["orbit_view"] = orbital_view.snapshot(state)
    return response


if __name__ == "__main__":
    app.run(
        host=config.LOCAL_HOST, port=config.validate_port("WEB_PORT", config.WEB_PORT),
        debug=False, load_dotenv=False,
    )