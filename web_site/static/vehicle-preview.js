function renderPart(select) {
    const option = select.selectedOptions[0];
    const panel = document.getElementById(select.getAttribute("aria-controls"));
    const part = option.dataset.part ? JSON.parse(option.dataset.part) : null;
    panel.querySelector("[data-part-name]").textContent = option.textContent.trim();
    panel.querySelector("[data-shape]").hidden = !part;
    panel.querySelector("[data-part-details]").hidden = !part;
    const empty = panel.querySelector("[data-no-part]");
    if (empty) empty.hidden = Boolean(part);
    if (!part) return;

    panel.querySelector("[data-programme]").textContent = part.programme;
    panel.querySelector("[data-game]").textContent = `${part.points} · ${part.cost} por unidad`;
    const source = panel.querySelector("[data-source]");
    source.hidden = !part.source;
    if (part.source) source.href = part.source;
    panel.querySelector("[data-real-facts]").replaceChildren(...part.facts.map(([label, value]) => {
        const row = document.createElement("div");
        const term = document.createElement("dt");
        const definition = document.createElement("dd");
        term.textContent = label;
        definition.textContent = value;
        row.append(term, definition);
        return row;
    }));
}

const launcher = document.querySelector("#vehicle-design");
function renderLimits() {
    const core = JSON.parse(launcher.elements.propulsor.selectedOptions[0].dataset.part);
    const upper = launcher.elements.etapa.selectedOptions[0].dataset.part;
    const [mass, diameter, height] = core.fairing;
    const allowed = upper ? Math.min(mass, JSON.parse(upper).capacity) : mass;
    document.querySelector("[data-launcher-limits]").textContent =
        `Cofia útil: ${allowed} kg · Ø ${diameter} × ${height} m`;
}

for (const select of launcher.querySelectorAll("select[aria-controls]")) {
    const render = () => { renderPart(select); renderLimits(); };
    select.addEventListener("change", render);
    render();
}
