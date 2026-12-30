const content = document.querySelector("[data-clock-url]");
const token = document.querySelector('meta[name="agency-token"]').content;
const connection = document.querySelector("#connection");
const clock = document.querySelector("#clock");
const telemetry = document.querySelector("#telemetry");
const objective = document.querySelector("#objective");
const orbitFields = document.querySelector("#orbit-fields");

function updateObjective() {
    const target = objective.value;
    orbitFields.disabled = orbitFields.hidden = target === "suborbital";
    const destination = document.querySelector("#destination-field");
    destination.hidden = !["visit", "surface"].includes(target);
    for (const name of ["altitud", "inclinacion", "nodo", "fase"]) {
        const input = orbitFields.querySelector(`[name="${name}"]`);
        input.disabled = target === "surface" || (name === "altitud" && target === "escape");
        input.closest("label").hidden = input.disabled;
    }
}

if (objective && orbitFields) {
    objective.addEventListener("change", updateObjective);
    updateObjective();
}

const planForm = document.querySelector("[data-orbit-preview]");
if (planForm) {
    const status = planForm.querySelector("[data-preview-status]");
    const geometryFields = ["objetivo", "destination", "zona", "espera", "altitud", "inclinacion", "nodo", "fase"];
    let timer, pending, revision = 0;
    function updatePreview() {
        clearTimeout(timer);
        pending?.abort();
        const request = ++revision;
        content.dispatchEvent(new CustomEvent("orbit:preview", {detail: null}));
        status.textContent = "Calculando la previsión…";
        timer = setTimeout(async () => {
            pending = new AbortController();
            try {
                const response = await fetch(planForm.dataset.orbitPreview, {
                    method: "POST", body: new FormData(planForm), signal: pending.signal,
                });
                if (response.status === 409) {
                    location.reload();
                    return;
                }
                const preview = await response.json();
                if (request !== revision) return;
                if (!response.ok) throw new Error(preview.error);
                content.dispatchEvent(new CustomEvent("orbit:preview", {detail: preview}));
                const orbit = preview.orbit ? `Vuelta de ${(preview.orbit.period / 60).toFixed(1)} min.` : "";
                const travel = preview.travel ? `Transferencia: ${preview.travel} · ${preview.delta_v.toFixed(2)} km/s estimados.` : "";
                status.textContent = `${preview.site.name} · hueco T+ ${preview.start}. ${travel} ${orbit}`;
            } catch (error) {
                if (request !== revision) return;
                status.textContent = `Previsión no disponible. ${error.message}`;
            }
        }, 180);
    }
    planForm.addEventListener("input", event => {
        if (geometryFields.includes(event.target.name)) updatePreview();
    });
    updatePreview();
}

function updateCancelDetail(select) {
    const label = select.form.querySelector("[data-cancel-detail]");
    const other = select.value === "otros";
    label.hidden = !other;
    label.querySelector("textarea").required = other;
}

function initCancelDetails() {
    telemetry.querySelectorAll('select[name="motivo"]').forEach(updateCancelDetail);
}
telemetry.addEventListener("change", event => {
    if (event.target.name === "motivo") updateCancelDetail(event.target);
});
initCancelDetails();

async function tick() {
    try {
        const tracked = content.dataset.flight ? `&vuelo=${encodeURIComponent(content.dataset.flight)}` : "";
        const response = await fetch(content.dataset.clockUrl + tracked, {
            method: "POST",
            headers: { "X-Agency-Token": token, "X-Agency-Context": content.dataset.agency },
            signal: AbortSignal.timeout(Number(content.dataset.clockTimeout)),
        });
        if (response.status === 409) {
            location.reload();
            return;
        }
        if (response.status === 503) {
            content.dispatchEvent(new Event("orbit:offline"));
            connection.textContent = "La partida está ocupada. Se reintentará la sincronización.";
            connection.hidden = false;
            return;
        }
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const next = await response.json();
        if (clock.innerHTML.trim() !== next.clock.trim()) clock.innerHTML = next.clock;
        const warp = clock.querySelector("[data-warp]").dataset.warp;
        for (const button of document.querySelectorAll(".warp button")) {
            button.setAttribute("aria-pressed", String(button.value === warp));
        }
        if (!telemetry.contains(document.activeElement) && !telemetry.querySelector("details[open]") &&
            telemetry.innerHTML.trim() !== next.telemetry.trim()) {
            const scroller = telemetry.querySelector(".table-wrap");
            const left = scroller?.scrollLeft ?? 0;
            telemetry.innerHTML = next.telemetry;
            initCancelDetails();
            const replacement = telemetry.querySelector(".table-wrap");
            if (replacement) replacement.scrollLeft = left;
        }
        if (next.orbit_view) content.dispatchEvent(new CustomEvent("orbit:sync", {detail: next.orbit_view}));
        if ("launch_view" in next) content.dispatchEvent(new CustomEvent("launch:sync", {detail: next.launch_view}));
        const summary = document.querySelector("#flight-summary");
        if (summary && next.flight_summary && !summary.contains(document.activeElement) &&
            summary.innerHTML.trim() !== next.flight_summary.trim()) summary.innerHTML = next.flight_summary;
        connection.hidden = true;
    } catch (error) {
        content.dispatchEvent(new Event("orbit:offline"));
        connection.textContent = "No se pudo actualizar la telemetría. Recarga si se ha reiniciado el servidor.";
        connection.hidden = false;
    } finally {
        setTimeout(tick, 1000);
    }
}

setTimeout(tick, 1000);
