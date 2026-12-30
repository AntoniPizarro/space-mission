(() => {
    const root = document.querySelector("#orbital-view");
    const source = root.querySelector("#orbital-snapshot");
    const canvas = root.querySelector("canvas");
    const ctx = canvas.getContext("2d");
    const picker = root.querySelector("#orbital-picker");
    const details = root.querySelector("#orbital-details");
    const surface = root.querySelector("#surface-probes");
    const notice = root.querySelector("#orbital-notice");
    const timeLabel = root.querySelector("#orbital-time");
    const center = root.querySelector("#celestial-center");
    const dateLabel = root.querySelector("#orbital-date");
    const scaleLabel = root.querySelector("#celestial-scale");
    const centerInfo = root.querySelector("#celestial-info");
    const previewCenter = root.querySelector("#preview-center");
    const zoomOut = root.querySelector('[data-view="out"]');
    const zoomIn = root.querySelector('[data-view="in"]');
    const minZoom = .8, maxZoom = 1.3;
    const colors = { own: getComputedStyle(root).getPropertyValue("--accent").trim(),
        rival: "#ffc585", external: "#c7baff", inactive: "#a3afbf" };
    let preview = null;
    const radians = Math.PI / 180;
    const format = new Intl.NumberFormat("es", { maximumFractionDigits: 2 });
    const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
    let data = JSON.parse(source.textContent);
    let received = performance.now();
    let online = false;
    let camera = { lon: 12, lat: 20, zoom: 1 };
    let land = [];
    let frame = 0;
    let globeDirty = true;
    let markers = [];
    let drag;
    let inspectedCenter = false;
    const globe = document.createElement("canvas");
    const ground = globe.getContext("2d");

    function currentBody() {
        return data.bodies.find(body => body.id === center.value);
    }

    function visibleObjects() {
        return data.objects.filter(obj => obj.body === center.value);
    }

    function updateDetails() {
        const obj = inspectedCenter ? currentBody() :
            visibleObjects().find(({ id }) => id === picker.value) ??
            data.bodies.find(({ id }) => `body:${id}` === picker.value);
        const natural = Boolean(obj?.model);
        const factsShown = !obj ? [] : natural ? [
            ["Tipo", obj.kind],
            ...(obj.parent && obj.position ? [["Orbita alrededor de", data.bodies.find(({ id }) => id === obj.parent).name],
                ["Distancia al centro", `${format.format(Math.round(Math.hypot(...obj.position) / 100) * 100)} km`]] : []),
            ...(obj.radius ? [["Radio medio (aprox.)", `${format.format(obj.radius)} km`]] : []),
            ...(obj.period ? [["Periodo", `${format.format(obj.period)} días`]] : []),
            ["Modelo", obj.model],
        ] : [
            ["Agencia", obj.agency || "Sin agencia"], ["Tipo", obj.kind], ["Estado", obj.status],
            ["Altitud", `${format.format(obj.altitude)} km`], ["Inclinación", `${format.format(obj.inclination)}°`],
            ["Nodo ascendente", `${format.format(obj.node)}°`], ["Velocidad", `${format.format(obj.speed)} km/s`],
            ["Periodo", `${format.format(obj.period / 60)} min`],
            ...(obj.price === null ? [] : [["Precio de compra", `${format.format(obj.price)} §`]]),
        ];
        const key = JSON.stringify(obj && [obj.id, obj.name, obj.group, factsShown]);
        if (details.dataset.key === (key ?? "")) return;
        details.dataset.key = key ?? "";
        if (!obj) {
            const text = document.createElement("p");
            text.className = "muted";
            text.textContent = "La ficha aparecerá al seleccionar un objeto.";
            details.replaceChildren(text);
            return;
        }
        const title = document.createElement("h3");
        title.textContent = obj.name;
        title.className = `orbit-${natural ? "natural" : obj.group}`;
        const facts = document.createElement("dl");
        for (const [label, value] of factsShown) {
            const term = document.createElement("dt");
            const definition = document.createElement("dd");
            term.textContent = label;
            definition.textContent = value;
            facts.append(term, definition);
        }
        details.replaceChildren(title, facts);
        if (!natural && obj.price !== null) {
            const link = document.createElement("a");
            link.className = "button";
            link.href = root.dataset.registryUrl;
            link.textContent = "Comprar en el registro orbital";
            details.append(link);
        }
    }

    function updatePicker() {
        const selected = picker.value;
        const candidates = [
            ...visibleObjects().map(({ id, name, agency }) => [id, `${name} · ${agency || "Sin agencia"}`]),
            ...data.bodies.filter(({ parent }) => parent === center.value).map(({ id, name }) => [`body:${id}`, name]),
        ];
        if (picker.options.length !== candidates.length + 1 || candidates.some(([id, label], i) =>
            picker.options[i + 1].value !== id || picker.options[i + 1].text !== label)) {
            picker.replaceChildren(new Option(candidates.length ? "Selecciona un objeto" : "No hay objetos en órbita", ""),
                ...candidates.map(([id, label]) => new Option(label, id)));
            if (candidates.some(([id]) => id === selected)) picker.value = selected;
        }
        picker.disabled = !candidates.length;
        if (selected && !picker.value) {
            notice.textContent = "El objeto seleccionado ya no está en órbita.";
            notice.hidden = false;
        }
        updateDetails();
        const labels = data.probes.filter(probe => probe.body === center.value)
            .map(probe => `${probe.name} · ${probe.agency}${probe.inactive ? " · Inoperativa" : ""}`);
        const list = surface.querySelector("ul");
        if (labels.join("\n") !== Array.from(list.children, item => item.textContent).join("\n")) {
            list.replaceChildren(...labels.map(label => {
                const item = document.createElement("li");
                item.textContent = label;
                return item;
            }));
        }
        surface.hidden = !labels.length;
    }

    function updateDate() {
        if (dateLabel.dateTime !== data.utc || !dateLabel.textContent.endsWith(" UTC")) {
            dateLabel.dateTime = data.utc;
            dateLabel.textContent = `${data.utc.slice(0, 19).replace("T", " · ")} UTC`;
        }
    }

    function sync(event) {
        if (center.value === "Earth" && data.earth_rotation !== event.detail.earth_rotation) globeDirty = true;
        data = event.detail;
        received = performance.now();
        online = true;
        updateDate();
        updatePicker();
        requestDraw();
    }

    function cameraProjection() {
        const lon = camera.lon * radians, lat = camera.lat * radians;
        const co = Math.cos(lon), si = Math.sin(lon), cl = Math.cos(lat), sl = Math.sin(lat);
        return ([x, y, z]) => {
            const equatorial = x * co + y * si;
            return [y * co - x * si, z * cl - equatorial * sl, z * sl + equatorial * cl];
        };
    }

    function paintGlobe(width, height, radius, project) {
        const body = currentBody();
        globe.width = canvas.width;
        globe.height = canvas.height;
        ground.setTransform(globe.width / width, 0, 0, globe.height / height, 0, 0);
        ground.translate(width / 2, height / 2);
        const halo = ground.createRadialGradient(0, 0, radius * .96, 0, 0, radius * 1.22);
        halo.addColorStop(0, body.color);
        halo.addColorStop(.24, `${body.color}55`);
        halo.addColorStop(1, "#07101d00");
        ground.fillStyle = halo;
        ground.fillRect(-radius * 1.22, -radius * 1.22, radius * 2.44, radius * 2.44);

        const ocean = ground.createRadialGradient(-radius * .25, -radius * .4, 0, 0, 0, radius);
        ocean.addColorStop(0, body.id === "Earth" ? "#142e50" : body.color);
        ocean.addColorStop(.9, body.id === "Earth" ? "#081a34" : "#182034");
        ocean.addColorStop(1, body.color);
        ground.beginPath();
        ground.arc(0, 0, radius, 0, 2 * Math.PI);
        ground.fillStyle = ocean;
        ground.fill();
        ground.strokeStyle = body.color;
        ground.stroke();

        if (body.id === "Saturn") {
            ground.beginPath();
            ground.ellipse(0, 0, radius * 1.58, radius * .36, -.23, 0, Math.PI);
            ground.strokeStyle = "#e1c18aaa";
            ground.lineWidth = Math.max(2, radius * .075);
            ground.stroke();
        }
        if (body.id !== "Earth") return;
        const rotation = data.earth_rotation * radians;
        ground.fillStyle = "#8bcbfa";
        for (const [a, b, c] of land) {
            const [x, y, z] = project([a * Math.cos(rotation) - b * Math.sin(rotation),
                a * Math.sin(rotation) + b * Math.cos(rotation), c]);
            if (z <= 0) continue;
            ground.globalAlpha = .15 + z * .61;
            const size = Math.max(.65, radius * .009 * (.55 + z * .45));
            ground.fillRect(x * radius - size / 2, -y * radius - size / 2, size, size);
        }
    }

    function paintObject(obj, project, radius, elapsed) {
        const selected = obj.id === picker.value;
        const angle = 2 * Math.PI * elapsed / obj.period;
        const visualScale = (1 + Math.min(1.7, 2.4 * obj.altitude / obj.radius)) / (obj.radius + obj.altitude);
        const along = project(obj.position).map(n => n * visualScale);
        const across = project(obj.quadrature).map(n => n * visualScale);
        const pointAt = (offset) => {
            const cos = Math.cos(angle - offset), sin = Math.sin(angle - offset);
            return along.map((n, i) => n * cos + across[i] * sin);
        };
        const visible = ([x, y, z]) => z >= 0 || x * x + y * y > 1;
        let last = pointAt(0);
        const color = colors[obj.group];
        ctx.strokeStyle = color;
        ctx.lineWidth = selected ? 2 : 1.25;
        ctx.lineCap = "round";
        for (let i = 1; i <= 25; i++) {
            const point = pointAt(i * .025);
            if (visible(last) && visible(point)) {
                ctx.globalAlpha = (selected ? .98 : .74) * (1 - i / 26) ** 1.6;
                ctx.beginPath();
                ctx.moveTo(last[0] * radius, -last[1] * radius);
                ctx.lineTo(point[0] * radius, -point[1] * radius);
                ctx.stroke();
            }
            last = point;
        }
        const head = pointAt(0);
        if (visible(head)) markers.push({ id: obj.id, group: obj.group, color, selected,
            x: head[0] * radius, y: -head[1] * radius, depth: head[2] });
    }

    function paintMarker({ x, y, color, group, selected }) {
        ctx.globalAlpha = 1;
        ctx.fillStyle = color;
        ctx.shadowColor = color;
        ctx.shadowBlur = 12;
        ctx.beginPath();
        if (group === "own") ctx.arc(x, y, 4, 0, 2 * Math.PI);
        else if (group === "external") ctx.rect(x - 3, y - 3, 6, 6);
        else if (group === "inactive") {
            ctx.arc(x, y, 4, 0, 2 * Math.PI);
            ctx.strokeStyle = color;
            ctx.lineWidth = 1.6;
            ctx.stroke();
            ctx.beginPath();
        }
        else if (group === "natural") {
            ctx.moveTo(x - 4, y);
            ctx.lineTo(x + 4, y);
            ctx.moveTo(x, y - 4);
            ctx.lineTo(x, y + 4);
            ctx.strokeStyle = color;
            ctx.lineWidth = 2;
            ctx.stroke();
        }
        else {
            ctx.moveTo(x, y - 5);
            ctx.lineTo(x + 5, y);
            ctx.lineTo(x, y + 5);
            ctx.lineTo(x - 5, y);
            ctx.closePath();
        }
        ctx.fill();
        if (selected) {
            ctx.strokeStyle = color;
            ctx.lineWidth = 1.4;
            ctx.beginPath();
            ctx.arc(x, y, 9, 0, 2 * Math.PI);
            ctx.stroke();
        }
        ctx.shadowBlur = 0;
    }

    function placeBodies(project, radius, extent) {
        const solar = center.value === "Sun";
        const children = data.bodies.filter(body => body.parent === center.value && body.position);
        const distances = children.map(body => Math.hypot(...body.position));
        if (!distances.length) return;
        const minimum = Math.min(...distances), maximum = Math.max(...distances);
        for (const [i, body] of children.entries()) {
            const distance = distances[i];
            const fraction = Math.log(distance / minimum) / (Math.log(maximum / minimum) || 1);
            const size = solar ? extent * (.19 + .81 * fraction) : radius * 1.16 +
                (extent - radius * 1.16) * (.2 + .8 * fraction);
            const [x, y, depth] = project(body.position).map(n => n / distance * size);
            if (!solar && depth < 0 && x * x + y * y < radius * radius) continue;
            const id = `body:${body.id}`;
            markers.push({ id, group: "natural", color: body.color, selected: id === picker.value,
                name: body.name, x, y: -y, depth: depth / radius });
        }
    }

    function paintPreview(project, radius) {
        if (!preview) return;
        const color = "#94ff99";
        const {orbit, site} = preview;
        ctx.save();
        ctx.globalAlpha = 1;
        ctx.strokeStyle = ctx.fillStyle = color;
        ctx.lineWidth = 1.5;
        if (orbit && center.value === preview.body) {
            const scale = radius * (1 + Math.min(1.7, 2.4 * orbit.altitude / orbit.radius)) / (orbit.radius + orbit.altitude);
            const a = project(orbit.position), b = project(orbit.quadrature);
            ctx.setLineDash([5, 4]);
            ctx.beginPath();
            let visible = false;
            for (let step = 0; step <= 120; step++) {
                const angle = step * Math.PI / 60;
                const [x, y, z] = a.map((v, i) => (v * Math.cos(angle) + b[i] * Math.sin(angle)) * scale);
                const nextVisible = z >= 0 || Math.hypot(x, y) > radius;
                if (nextVisible && visible) ctx.lineTo(x, -y);
                else if (nextVisible) ctx.moveTo(x, -y);
                visible = nextVisible;
            }
            ctx.stroke();
        }
        const lon = (site.lon + data.earth_rotation) * radians, lat = site.lat * radians;
        const [x, y, z] = project([Math.cos(lat) * Math.cos(lon), Math.cos(lat) * Math.sin(lon), Math.sin(lat)]);
        if (center.value === "Earth" && z > 0) {
            ctx.beginPath();
            ctx.arc(x * radius, -y * radius, 4, 0, 2 * Math.PI);
            ctx.fill();
        }
        ctx.restore();
    }

    function draw(now) {
        frame = 0;
        const width = canvas.clientWidth, height = canvas.clientHeight;
        if (!width || !height) return;
        const pixelRatio = Math.min(devicePixelRatio, 2);
        const w = Math.round(width * pixelRatio), h = Math.round(height * pixelRatio);
        if (canvas.width !== w || canvas.height !== h) {
            canvas.width = w;
            canvas.height = h;
            globeDirty = true;
        }
        const project = cameraProjection();
        const viewport = Math.min(width, height);
        const radius = viewport * (center.value === "Sun" ? .065 : .22) * camera.zoom;
        if (globeDirty) {
            paintGlobe(width, height, radius, project);
            globeDirty = false;
        }
        const age = Math.max(0, now - received);
        // Interpola entre actualizaciones, sin prolongar una señal interrumpida.
        const elapsed = online && !reducedMotion.matches ? Math.min(age, 1000) * data.warp / 1000 : 0;
        ctx.setTransform(1, 0, 0, 1, 0, 0);
        ctx.globalAlpha = 1;
        ctx.clearRect(0, 0, w, h);
        ctx.drawImage(globe, 0, 0);
        ctx.setTransform(w / width, 0, 0, h / height, w / 2, h / 2);
        markers = [];
        paintPreview(project, radius);
        for (const obj of visibleObjects()) paintObject(obj, project, radius, elapsed);
        placeBodies(project, radius, viewport * .35 * camera.zoom);
        markers.sort((a, b) => a.depth - b.depth).forEach(paintMarker);
        if (center.value === "Sun") {
            ctx.font = "11px system-ui";
            ctx.fillStyle = "#edf5ff";
            for (const marker of markers) {
                if (width >= 420 || marker.selected) ctx.fillText(marker.name, marker.x + 7, marker.y - 5);
            }
        }
        const count = visibleObjects().length + data.bodies.filter(body => body.parent === center.value && body.position).length;
        const label = `${currentBody().name} · ${count} en órbita · ${!online ? "Último estado" : data.warp ? `${data.warp}×` : "Pausa"}`;
        if (timeLabel.textContent !== label) timeLabel.textContent = label;
        if (visibleObjects().length && online && data.warp &&
            age < 1000 && !reducedMotion.matches) requestDraw();
    }

    function requestDraw() {
        if (ctx && !frame) frame = requestAnimationFrame(draw);
    }

    function adjust(lon, lat, zoom) {
        camera.lon = (camera.lon + lon) % 360;
        camera.lat = Math.min(89, Math.max(-89, camera.lat + lat));
        camera.zoom = Math.min(maxZoom, Math.max(minZoom, camera.zoom * zoom));
        zoomOut.disabled = camera.zoom <= minZoom;
        zoomIn.disabled = camera.zoom >= maxZoom;
        globeDirty = true;
        requestDraw();
    }

    picker.addEventListener("change", () => {
        inspectedCenter = false;
        notice.hidden = true;
        updateDetails();
        requestDraw();
    });
    centerInfo.addEventListener("click", () => {
        picker.value = "";
        inspectedCenter = true;
        updateDetails();
        requestDraw();
    });
    center.addEventListener("change", () => {
        picker.value = "";
        inspectedCenter = true;
        notice.hidden = true;
        const body = currentBody();
        canvas.setAttribute("aria-label", `${body.name} y objetos en su entorno`);
        scaleLabel.textContent = body.id === "Sun" ? "Distancias heliocéntricas comprimidas; tamaños fuera de escala." :
            "Distancias y tamaños ajustados para la visualización.";
        updatePicker();
        adjust(0, 0, 1);
    });
    previewCenter?.addEventListener("click", () => {
        center.value = preview.body;
        center.dispatchEvent(new Event("change"));
    });
    const feed = root.closest("[data-clock-url]");
    feed.addEventListener("orbit:sync", sync);
    feed.addEventListener("orbit:preview", event => {
        preview = event.detail;
        if (previewCenter) previewCenter.disabled = !preview?.body;
        requestDraw();
    });
    feed.addEventListener("orbit:offline", () => {
        online = false;
        requestDraw();
    });
    if (!ctx || !ground) {
        root.querySelector(".orbital-scene").hidden = true;
        notice.textContent = "El navegador no puede dibujar el globo. Puedes consultar los objetos en la lista.";
        notice.hidden = false;
        return;
    }
    root.querySelector(".orbital-controls").addEventListener("click", event => {
        const command = event.target.closest("button")?.dataset.view;
        if (command === "reset") {
            camera = { lon: 12, lat: 20, zoom: 1 };
            adjust(0, 0, 1);
        } else if (command) {
            adjust(command === "left" ? -15 : command === "right" ? 15 : 0,
                command === "up" ? 12 : command === "down" ? -12 : 0,
                command === "in" ? 1.16 : command === "out" ? 1 / 1.16 : 1);
        }
    });
    canvas.addEventListener("pointerdown", event => {
        if (event.button !== 0 || drag) return;
        drag = { id: event.pointerId, x: event.clientX, y: event.clientY, moved: false };
        canvas.setPointerCapture(event.pointerId);
    });
    canvas.addEventListener("pointermove", event => {
        if (drag?.id !== event.pointerId) return;
        const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
        if (!drag.moved && Math.hypot(dx, dy) < 4) return;
        drag = { id: event.pointerId, x: event.clientX, y: event.clientY, moved: true };
        adjust(-dx * .45, dy * .45, 1);
    });
    canvas.addEventListener("pointerup", event => {
        if (drag?.id !== event.pointerId) return;
        if (!drag.moved) {
            const box = canvas.getBoundingClientRect();
            const x = event.clientX - box.left - box.width / 2, y = event.clientY - box.top - box.height / 2;
            let distance = 15;
            let nearest;
            for (const marker of markers) {
                const d = Math.hypot(x - marker.x, y - marker.y);
                if (d <= distance) { distance = d; nearest = marker; }
            }
            if (nearest) {
                picker.value = nearest.id;
                picker.dispatchEvent(new Event("change"));
            }
        }
        drag = null;
    });
    canvas.addEventListener("lostpointercapture", () => { drag = null; });
    canvas.addEventListener("wheel", event => {
        if (!event.ctrlKey) return;
        event.preventDefault();
        adjust(0, 0, event.deltaY < 0 ? 1.08 : 1 / 1.08);
    }, { passive: false });
    new ResizeObserver(requestDraw).observe(canvas);
    reducedMotion.addEventListener("change", requestDraw);
    fetch(source.dataset.landUrl)
        .then(response => {
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            return response.json();
        })
        .then(points => {
            land = points.map(([lon, lat]) => [Math.cos(lat * radians) * Math.cos(lon * radians),
                Math.cos(lat * radians) * Math.sin(lon * radians), Math.sin(lat * radians)]);
            globeDirty = true;
            requestDraw();
        })
        .catch(error => {
            root.querySelector(".orbital-credit").append(" No se pudo cargar el mapa de continentes.");
            console.warn("No se pudo cargar la cartografía orbital.", error);
        });
    updateDate();
    updatePicker();
    requestDraw();
})();
