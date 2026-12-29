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
    panel.querySelector("[data-game]").textContent = `${part.points} · ${part.cost} por vuelo`;
    panel.querySelector("[data-source]").href = part.source;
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

for (const select of document.querySelectorAll("#vehicle-design select[aria-controls]")) {
    select.addEventListener("change", () => renderPart(select));
    window.addEventListener("pageshow", () => renderPart(select));
}
