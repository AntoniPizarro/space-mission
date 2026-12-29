for (const editor of document.querySelectorAll("[data-identity-editor]")) {
    const preview = editor.querySelector(".identity-preview");
    const badge = preview.querySelector(".emblem");
    const image = badge.querySelector("use");
    const grid = editor.querySelector(".emblem-grid");
    const color = editor.querySelector('[name="color"]');
    function updatePreview() {
        badge.className = `emblem palette-${color.value}`;
        grid.className = `emblem-grid palette-${color.value}`;
        image.setAttribute("href", `${preview.dataset.iconUrl}#${grid.querySelector(":checked").value}`);
    }
    grid.addEventListener("change", updatePreview);
    color.addEventListener("change", updatePreview);
    updatePreview();
}
