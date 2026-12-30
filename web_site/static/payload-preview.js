const payloadDesigner = document.querySelector("#payload-design");
const payloadStats = document.querySelector("#payload-stats");
const payloadNumber = new Intl.NumberFormat("es", { maximumFractionDigits: 2 });

function renderPayload() {
    let mass = 0, diameter = 0, height = 0, cost = 0;
    for (const select of payloadDesigner.querySelectorAll("[data-module]")) {
        const stats = select.selectedOptions[0].dataset.stats;
        if (!stats) continue;
        const [moduleMass, moduleDiameter, moduleHeight, moduleCost] = JSON.parse(stats);
        mass += moduleMass;
        diameter = Math.max(diameter, moduleDiameter);
        height += moduleHeight;
        cost += moduleCost;
    }
    for (const [field, value, unit] of [
        ["mass", mass, "kg"], ["diameter", diameter, "m"], ["height", height, "m"], ["cost", cost, "§"],
    ]) {
        payloadStats.querySelector(`[data-${field}]`).textContent = `${payloadNumber.format(value)} ${unit}`;
    }
}

payloadDesigner.addEventListener("change", renderPayload);
renderPayload();
