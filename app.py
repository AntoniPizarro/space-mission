from secrets import compare_digest, token_urlsafe
from sqlite3 import OperationalError
from time import time

from flask import Flask, abort, flash, redirect, render_template, request, session, url_for

import config
from service import agency, launch_camera, orbital_view
from service.flight_profiles import earth_transfer, map_body
from service.game_store import game, is_contention
from service.parts import FAIRINGS, LAUNCHER_SLOTS, NO_UPPER, UPPER_MASS_LIMITS
from web_site.catalog import ALL_PARTS, CATEGORIES

app = Flask(
    __name__, template_folder="web_site/templates", static_folder="web_site/static"
)
app.config.from_mapping(
    SECRET_KEY=token_urlsafe(32),
    SESSION_COOKIE_SAMESITE="Lax",
    GAME_DATABASE=config.GAME_DATABASE,
)

SECTIONS = {
    "control": "Control de misión", "plan": "Planificación", "vehiculos": "Almacén de vehículos",
    "payloads": "Diseñador de carga útil",
    "market": "Mercado abierto", "missions": "Misiones", "agencia": "Agencia",
    "personal": "Personal", "acuerdos": "Acuerdos", "map": "Mapa del Sistema Solar",
    "orbita": "Registro orbital", "calculos": "Calculadora",
}


@app.errorhandler(OperationalError)
def database_error(error):
    if not is_contention(error):
        raise error
    app.logger.warning("Partida temporalmente ocupada: %s", error)
    return "La partida está ocupada. Inténtalo de nuevo.", 503, {"Retry-After": "1"}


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
        extra.update(slots=LAUNCHER_SLOTS, no_upper=NO_UPPER, fairings=FAIRINGS, upper_limits=UPPER_MASS_LIMITS)
    if section == "control":
        extra["launch_view"] = launch_camera.snapshot(state)
    if section in {"plan", "map"}:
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
            if submitted and not agency.must_found(state):
                agency.sync_clock(state, time())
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
            actor = state["player"]
            if not agency.must_found(state):
                agency.sync_clock(state, time())
            if state["player"] != actor or agency.must_found(state):
                flash("La agencia al mando quebró antes del cambio solicitado.", "error")
                return redirect(url_for("console", section="agencia"), code=303)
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
        if section == "plan" and (plan_id := request.args.get("plan_id")):
            try:
                plan = agency.pending_plan(state, plan_id, state["player"])
            except agency.AgencyError as error:
                return mission_console(state, section, error=str(error)), 404
            return mission_console(state, section, draft={**plan["form"], "plan_id": plan_id})
        if section == "calculos" and request.args.get("calculation") == "transfer":
            try:
                first = agency.number(request.args, "from_altitude", 180, 40000)
                second = agency.number(request.args, "to_altitude", 180, 40000)
            except agency.AgencyError as error:
                return mission_console(state, section, error=str(error)), 400
            return mission_console(state, section, transfer=earth_transfer(first, second))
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
    form = {**request.form, "objectives": request.form.getlist("objectives")}
    if kind == "design":
        form.pop("carga", None)
    section = request.form.get("seccion", "control")
    if section not in SECTIONS:
        abort(400)
    if kind == "launch":
        abort(404)
    try:
        with game(app.config["GAME_DATABASE"], write=True) as state:
            if agency.must_found(state):
                abort(409, description="Funda tu agencia antes de emitir órdenes.")
            actor = state["player"]
            if request.form.get("agencia_en_control") != actor:
                flash("La orden no se aplicó: la agencia al mando cambió.", "error")
                return redirect(url_for("console", section=section), code=303)
            agency.sync_clock(state, time())
            if agency.must_found(state):
                return redirect(url_for("foundation"), code=303)
            if state["player"] != actor:
                flash("La orden no se aplicó: tu agencia quebró y otra tomó el mando.", "error")
                return redirect(url_for("console", section=section), code=303)
            if kind == "preview":
                agency.choice(request.form, "zona", agency.LAUNCH_SITES)
                plan = agency.flight_plan(state, form, preview=True)
                return mission_console(
                    state, "plan", draft=form, preview=plan,
                    encounters=agency.forecast(state, plan),
                    budget=agency.flight_evaluation(state, plan),
                )
            agency.action(state, kind, form)
            if kind == "save_plan":
                flash("Planificación guardada como pendiente. Todavía no se ha reservado un vuelo.", "success")
                section = "control"
            if kind == "identity":
                flash("Identidad actualizada.", "success")
    except agency.AgencyError as error:
        if kind in {"preview", "save_plan"}:
            with game(app.config["GAME_DATABASE"]) as state:
                return mission_console(state, "plan", draft=form, error=str(error)), 400
        if kind == "identity":
            with game(app.config["GAME_DATABASE"]) as state:
                return mission_console(state, "agencia", draft=request.form, error=str(error)), 400
        if kind in {"design", "design_payload"}:
            with game(app.config["GAME_DATABASE"]) as state:
                editor = "vehiculos" if kind == "design" else "payloads"
                return mission_console(state, editor, draft=request.form, error=str(error)), 400
        flash(str(error), "error")
    return redirect(url_for("console", section=section), code=303)


@app.post("/prevision-orbital")
def orbit_preview():
    check_token(request.form.get("csrf", ""))
    with game(app.config["GAME_DATABASE"]) as state:
        if agency.must_found(state) or request.form.get("agencia_en_control") != state["player"]:
            abort(409)
        try:
            target = agency.choice(request.form, "objetivo", agency.TARGETS)
            site = agency.choice(request.form, "zona", agency.LAUNCH_SITES)
            _, _, start = agency.launch_window(state, request.form)
            orbit, body, travel, delta_v = agency.flight_geometry(request.form, target, start + 780)
        except agency.AgencyError as error:
            return {"error": str(error)}, 400
        label, lat, lon, cadence = agency.LAUNCH_SITES[site]
        return {
            "site": {"name": label, "lat": lat, "lon": lon, "cadence": cadence},
            "start": elapsed(start),
            "body": map_body(body), "travel": elapsed(travel) if travel else None, "delta_v": delta_v,
            "orbit": {"position": orbit.position(orbit.epoch),
                      "quadrature": orbit.position(orbit.epoch + orbit.period / 4),
                      "period": orbit.period, "altitude": orbit.altitude,
                      "radius": orbit.body_radius} if orbit else None,
        }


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
        agency.sync_clock(state, time())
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
    if section == "control":
        response["launch_view"] = launch_camera.snapshot(state, request.args.get("vuelo"))
    if section in {"plan", "map"}:
        response["orbit_view"] = orbital_view.snapshot(state)
    if section == "plan":
        response["flight_summary"] = render_template("_flight_summary.html", **context)
    return response


if __name__ == "__main__":
    app.run(
        host=config.LOCAL_HOST, port=config.validate_port("WEB_PORT", config.WEB_PORT),
        debug=False, load_dotenv=False,
    )