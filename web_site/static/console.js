const content = document.querySelector("[data-clock-url]");
const token = document.querySelector('meta[name="agency-token"]').content;
const connection = document.querySelector("#connection");
const clock = document.querySelector("#clock");
const telemetry = document.querySelector("#telemetry");
const objective = document.querySelector("#objective");
const orbitFields = document.querySelector("#orbit-fields");

function updateObjective() {
    orbitFields.disabled = orbitFields.hidden = objective.value === "suborbital";
}

if (objective && orbitFields) {
    objective.addEventListener("change", updateObjective);
    updateObjective();
}

async function tick() {
    try {
        const response = await fetch(content.dataset.clockUrl, {
            method: "POST",
            headers: { "X-Agency-Token": token, "X-Agency-Context": content.dataset.agency },
            signal: AbortSignal.timeout(4500),
        });
        if (response.status === 409) {
            location.reload();
            return;
        }
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const next = await response.json();
        if (clock.innerHTML.trim() !== next.clock.trim()) clock.innerHTML = next.clock;
        const warp = clock.querySelector("[data-warp]").dataset.warp;
        for (const button of document.querySelectorAll(".warp button")) {
            button.setAttribute("aria-pressed", String(button.value === warp));
        }
        if (!telemetry.contains(document.activeElement) && telemetry.innerHTML.trim() !== next.telemetry.trim()) {
            const scroller = telemetry.querySelector(".table-wrap");
            const left = scroller?.scrollLeft ?? 0;
            telemetry.innerHTML = next.telemetry;
            const replacement = telemetry.querySelector(".table-wrap");
            if (replacement) replacement.scrollLeft = left;
        }
        if (next.orbit_view) content.dispatchEvent(new CustomEvent("orbit:sync", {detail: next.orbit_view}));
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
