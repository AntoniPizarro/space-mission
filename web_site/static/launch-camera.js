import * as THREE from "./vendor/three/three.module.min.js";

const root = document.querySelector("#launch-view");
const source = root.querySelector("#launch-snapshot");
const canvas = root.querySelector("canvas");
const notice = root.querySelector(".launch-notice");
const picker = root.querySelector("#launch-flight");
const cameraButtons = [...root.querySelectorAll("[data-camera]")];
const phaseLabel = root.querySelector("[data-launch-phase]");
const timeLabel = root.querySelector("[data-launch-time]");
const altitudeLabel = root.querySelector("[data-launch-altitude]");
const feed = root.closest("[data-clock-url]");
const storageKey = `launch-camera:${feed.dataset.agency}`;
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const accent = getComputedStyle(root).getPropertyValue("--accent").trim();
const format = new Intl.NumberFormat("es", { maximumFractionDigits: 1 });
const PARTICLES = { exhaust: 420, smoke: 260, burst: 220 };
const FRAME_INTERVAL = 1000 / 31;
const PAD_RANGE_KM = 25;

let data = JSON.parse(source.textContent);
let received = performance.now();
let online = false, onScreen = true, request = 0, lastDraw = 0, effectTime = 0;
let preferences = { camera: "auto", flight: "" };
try {
    preferences = { ...preferences, ...JSON.parse(sessionStorage.getItem(storageKey)) };
} catch {
    // Sin almacenamiento de sesión se usan los valores iniciales.
}

function savePreferences() {
    try {
        sessionStorage.setItem(storageKey, JSON.stringify(preferences));
    } catch {
        // La selección sigue activa hasta recargar la página.
    }
}

const clamp = value => Math.max(0, Math.min(1, value));
const smooth = value => { const v = clamp(value); return v * v * (3 - 2 * v); };
const lerp = THREE.MathUtils.lerp;

function currentFrame(now) {
    const frames = data.frames;
    const time = data.time + (online ? (now - received) / 1000 * data.warp : 0);
    let index = frames.length - 1;
    while (index && frames[index].time > time) index--;
    const from = frames[index], to = frames[index + 1];
    if (!to) return from;
    const mix = clamp((time - from.time) / (to.time - from.time));
    const frame = { ...from };
    for (const [key, value] of Object.entries(from)) {
        if (typeof value === "number") frame[key] = lerp(value, to[key], mix);
    }
    return frame;
}

function updateReadout(frame) {
    if (phaseLabel.textContent !== frame.label) phaseLabel.textContent = frame.label;
    const elapsed = Math.trunc(frame.time - data.start), seconds = Math.abs(elapsed);
    const pad = value => String(value).padStart(2, "0");
    const days = Math.floor(seconds / 86400);
    timeLabel.textContent = `T${elapsed < 0 ? "−" : "+"} ${days ? `${days} d · ` : ""}` +
        `${pad(Math.floor(seconds / 3600) % 24)}:${pad(Math.floor(seconds / 60) % 60)}:${pad(seconds % 60)}`;
    altitudeLabel.textContent = frame.phase === "gone" ? "—" :
        frame.altitude < 1 ? `${format.format(frame.altitude * 1000)} m` : `${format.format(frame.altitude)} km`;
}

function updatePicker() {
    const same = picker.options.length === data.flights.length && data.flights.every(({ id, name }, index) =>
        picker.options[index].value === id && picker.options[index].text === name);
    if (!same) picker.replaceChildren(...data.flights.map(({ id, name }) => new Option(name, id)));
    if (document.activeElement !== picker) picker.value = data.id;
}

function selectCamera(name) {
    preferences.camera = cameraButtons.some(button => button.dataset.camera === name) ? name : "auto";
    for (const button of cameraButtons) {
        button.setAttribute("aria-pressed", String(button.dataset.camera === preferences.camera));
    }
}

const material = (color, options = {}) => new THREE.MeshLambertMaterial({ color, flatShading: true, ...options });
const mesh = (geometry, surface, x = 0, y = 0, z = 0) => {
    const item = new THREE.Mesh(geometry, surface);
    item.position.set(x, y, z);
    return item;
};
const cylinder = (top, bottom, height, sides = 14) => new THREE.CylinderGeometry(top, bottom, height, sides);

function dispose(object) {
    object.removeFromParent();
    object.traverse(item => {
        item.geometry?.dispose();
        for (const surface of [item.material].flat()) {
            surface?.map?.dispose();
            surface?.dispose();
        }
    });
}

function buildStage({ height, diameter, engines }, color) {
    const stage = new THREE.Group(), radius = diameter / 2;
    stage.add(mesh(cylinder(radius, radius, height), material(color), 0, height / 2));
    stage.add(mesh(cylinder(radius * 1.01, radius * 1.01, height * .06), material(accent), 0, height * .82));
    const nozzle = engines > 1 ? radius * .24 : radius * .5;
    for (let index = 0; index < engines; index++) {
        const angle = index / Math.max(1, engines - 1) * Math.PI * 2;
        const ring = engines > 1 && index ? radius * .65 : 0;
        stage.add(mesh(cylinder(nozzle * .55, nozzle, nozzle * 1.4, 8), material("#39424d"),
            Math.cos(angle) * ring, -nozzle * .6, Math.sin(angle) * ring));
    }
    return stage;
}

function buildVehicle(shape) {
    const group = new THREE.Group(), stack = new THREE.Group();
    const core = buildStage(shape.core, "#dfe4e8");
    stack.add(core);
    let top = shape.core.height;
    let upper = null;
    if (shape.upper) {
        upper = buildStage(shape.upper, "#c4ccd4");
        upper.position.y = top;
        stack.add(upper);
        top += shape.upper.height;
    }
    const fairing = [0, Math.PI].map(start => {
        const half = new THREE.Group(), radius = shape.fairing.diameter / 2, height = shape.fairing.height;
        const surface = material("#eef1f3", { side: THREE.DoubleSide });
        half.add(mesh(new THREE.CylinderGeometry(radius, radius, height * .6, 8, 1, true, start, Math.PI), surface, 0, height * .3));
        half.add(mesh(new THREE.CylinderGeometry(radius * .08, radius, height * .4, 8, 1, true, start, Math.PI), surface, 0, height * .8));
        half.position.y = top;
        stack.add(half);
        return half;
    });

    const { diameter, height } = shape.payload;
    const payload = new THREE.Group(), radius = diameter / 2;
    payload.add(mesh(new THREE.BoxGeometry(diameter * .7, height * .85, diameter * .7), material("#b99b58"), 0, height * .55));
    payload.add(mesh(cylinder(radius, radius, height * .12, 8), material("#59636e"), 0, height * .06));
    payload.add(mesh(cylinder(radius * .18, radius * .3, height * .1, 8), material("#39424d"), 0, -height * .05));
    const panels = [-1, 1].map(side => {
        const panel = mesh(new THREE.BoxGeometry(diameter * 1.6, height * .4, .03), material("#28456f"), side * diameter * 1.2, height * .6);
        payload.add(panel);
        return panel;
    });
    const legLength = Math.max(diameter, height) * .7;
    const legs = Array.from({ length: 4 }, (_, index) => {
        const mount = new THREE.Group(), hinge = new THREE.Group();
        mount.rotation.y = Math.PI / 4 + index * Math.PI / 2;
        hinge.position.x = radius * .95;
        hinge.add(mesh(cylinder(legLength * .035, legLength * .05, legLength, 6), material("#d5dade"), 0, -legLength / 2));
        hinge.add(mesh(cylinder(legLength * .12, legLength * .12, legLength * .03, 8), material(accent), 0, -legLength));
        mount.add(hinge);
        payload.add(mount);
        return hinge;
    });
    group.add(stack, payload);
    const total = top + shape.fairing.height;
    return {
        group, stack, core, upper, fairing, payload, panels, legs, total, payloadBase: top, shape,
        mount: total * .035, legHeight: legLength * Math.cos(Math.PI / 5),
        payloadSpan: Math.max(diameter, height) * 3,
    };
}

function buildPad(height, width) {
    const pad = new THREE.Group();
    const concrete = material("#7d8286"), steel = material("#4c5966");
    pad.add(mesh(cylinder(height * 2.6, height * 2.6, .2, 40), concrete, 0, -.1));
    pad.add(mesh(cylinder(width * 1.3, width * 1.6, height * .035, 12), steel, 0, height * .0175));
    const tower = new THREE.Group(), side = height * .07, tall = height * 1.05;
    for (const [x, z] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) {
        tower.add(mesh(new THREE.BoxGeometry(side * .16, tall, side * .16), steel, x * side / 2, tall / 2, z * side / 2));
    }
    for (let level = 1; level <= 8; level++) {
        tower.add(mesh(new THREE.BoxGeometry(side * 1.15, side * .12, side * 1.15), steel, 0, tall * level / 8));
    }
    tower.add(mesh(new THREE.BoxGeometry(side * 1.3, side * .3, side * 1.3), material(accent), 0, tall));
    tower.position.x = -(width * 1.6 + side);
    pad.add(tower);
    pad.add(mesh(new THREE.BoxGeometry(height * .9, height * .22, height * .5), material("#8c9297"), -height * 1.7, height * .11, -height * 1.6));
    for (const z of [-1, 1]) {
        pad.add(mesh(new THREE.SphereGeometry(height * .12, 10, 7), material("#c9ced2"), height * 1.6, height * .12, z * height * .5 - height));
    }
    const landing = new THREE.Group();
    landing.add(mesh(cylinder(22, 22, .1, 32), concrete, 0, -.05));
    landing.add(mesh(new THREE.RingGeometry(15, 16, 32).rotateX(-Math.PI / 2), material(accent), 0, .04));
    // Coincide con LANDING_OFFSET_KM de service/launch_camera.py.
    landing.position.x = 350;
    pad.add(landing);
    return pad;
}

// Cada partícula es una función cerrada de su semilla y del tiempo: la reserva es fija a cualquier ritmo.
const MOTION = {
    exhaust: `
        float age = fract(position.x + uTime * 1.7);
        float ring = sqrt(position.z) * mix(uRadius, uSpread, age);
        vec3 point = vec3(cos(turn) * ring, -age * uLength, sin(turn) * ring);
        float size = uRadius * 1.1 + uSpread * .75 * age;
        vHeat = 1. - age * 1.5;
        vAlpha = uAmount * pow(1. - age, 1.4) * .75;`,
    smoke: `
        float age = fract(position.x + uTime * .13);
        float ring = uSpread * (.12 + age * (.45 + position.z));
        vec3 point = vec3(cos(turn) * ring, uLength * age * (.25 + position.z * .75), sin(turn) * ring);
        float size = uRadius * (.7 + age * 2.2);
        vHeat = -.4;
        vAlpha = uAmount * (1. - age) * smoothstep(0., .1, age) * .5;`,
    burst: `
        float height = position.z * 2. - 1.;
        float ring = sqrt(1. - height * height);
        float reach = uSpread * sqrt(uAmount) * (.35 + position.x * .65);
        vec3 point = vec3(cos(turn) * ring, height, sin(turn) * ring) * reach;
        float size = uRadius * (.6 + uAmount * 2.);
        vHeat = 1. - uAmount * 2.4;
        vAlpha = step(.0001, uAmount) * (1. - uAmount) * .8;`,
};

function buildParticles(kind) {
    const count = PARTICLES[kind], seeds = new Float32Array(count * 3);
    let seed = 17;
    for (let index = 0; index < seeds.length; index++) {
        seed = (seed * 48271) % 2147483647;
        seeds[index] = seed / 2147483647;
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(seeds, 3));
    const surface = new THREE.ShaderMaterial({
        transparent: true, depthWrite: false,
        uniforms: Object.fromEntries(["uTime", "uAmount", "uRadius", "uSpread", "uLength", "uScale"]
            .map(name => [name, { value: 0 }])),
        vertexShader: `
            uniform float uTime, uAmount, uRadius, uSpread, uLength, uScale;
            varying float vHeat, vAlpha;
            void main() {
                float turn = position.y * 6.28318;
                ${MOTION[kind]}
                vec4 view = modelViewMatrix * vec4(point, 1.);
                gl_Position = projectionMatrix * view;
                gl_PointSize = min(size * uScale / max(.01, -view.z), 160.);
            }`,
        fragmentShader: `
            varying float vHeat, vAlpha;
            void main() {
                float edge = 1. - smoothstep(.15, .5, length(gl_PointCoord - .5));
                vec3 smoke = vec3(.70, .72, .74), flame = vec3(1., .55, .18), core = vec3(1., .95, .78);
                vec3 color = mix(smoke, flame, smoothstep(0., .4, vHeat));
                gl_FragColor = vec4(mix(color, core, smoothstep(.5, 1., vHeat)), vAlpha * edge);
            }`,
    });
    const points = new THREE.Points(geometry, surface);
    points.frustumCulled = false;
    return points;
}

function setParticles(points, amount, radius, spread, length, scale) {
    points.visible = amount > .001;
    const uniforms = points.material.uniforms;
    uniforms.uTime.value = effectTime;
    uniforms.uAmount.value = amount;
    uniforms.uRadius.value = radius;
    uniforms.uSpread.value = spread;
    uniforms.uLength.value = length;
    uniforms.uScale.value = scale;
}

function createScene() {
    const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
    renderer.autoClear = false;
    const scene = new THREE.Scene(), backdrop = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(), backdropCamera = new THREE.PerspectiveCamera(45, 1, 1, 1e9);
    for (const target of [scene, backdrop]) {
        const sun = new THREE.DirectionalLight("#fff4df", 2.6);
        sun.position.set(-3, 4, 5);
        target.add(sun, new THREE.HemisphereLight("#c5dcf0", "#4a4f55", 1.3));
    }
    // Anillos concéntricos: un solo triángulo de 90 km pierde precisión junto a la cámara.
    const rings = [0, .0003, .005, .07, 1].map(distance => new THREE.Vector2(distance, 0));
    const ground = mesh(new THREE.LatheGeometry(rings, 64), material("#5d6653", { transparent: true, side: THREE.DoubleSide }));
    const exhaust = buildParticles("exhaust"), smoke = buildParticles("smoke"), burst = buildParticles("burst");
    scene.add(ground, exhaust, smoke, burst);

    const starPositions = [];
    for (let index = 0; index < 500; index++) {
        const height = 1 - 2 * (index + .5) / 500, turn = index * 2.39996 + Math.sin(index * 12.9898) * 2;
        const ring = Math.sqrt(1 - height * height);
        starPositions.push(Math.cos(turn) * ring * 1000, height * 1000, Math.sin(turn) * ring * 1000);
    }
    const starGeometry = new THREE.BufferGeometry();
    starGeometry.setAttribute("position", new THREE.Float32BufferAttribute(starPositions, 3));
    const stars = new THREE.Points(starGeometry, new THREE.PointsMaterial({
        color: "#dfe8f5", size: 1.6, sizeAttenuation: false, transparent: true, depthTest: false, depthWrite: false,
    }));
    stars.renderOrder = -1;
    const planetSpin = new THREE.Group();
    backdrop.add(stars, planetSpin);

    let vehicle, vehicleKey, pad, planet, bodyKey, land = null;
    const sky = new THREE.Color(), daySky = new THREE.Color("#6592b3"), space = new THREE.Color("#02050b");
    const centre = new THREE.Vector3(), eye = new THREE.Vector3(), look = new THREE.Vector3(), up = new THREE.Vector3();

    function earthTexture() {
        const map = document.createElement("canvas");
        map.width = 720;
        map.height = 360;
        const context = map.getContext("2d");
        context.fillStyle = data.body.color;
        context.fillRect(0, 0, 720, 360);
        context.fillStyle = "#5d7052";
        for (const [lon, lat] of land) {
            context.fillStyle = lat < -65 || lat > 74 ? "#cfd8dd" : "#5d7052";
            context.fillRect((lon + 179) * 2, (89 - lat) * 2, 4, 4);
        }
        const texture = new THREE.CanvasTexture(map);
        texture.colorSpace = THREE.SRGBColorSpace;
        return texture;
    }

    function updateModels() {
        const nextVehicle = JSON.stringify(data.vehicle);
        if (nextVehicle !== vehicleKey) {
            if (vehicle) {
                exhaust.removeFromParent();
                dispose(vehicle.group);
                dispose(pad);
            }
            vehicleKey = nextVehicle;
            vehicle = buildVehicle(data.vehicle);
            vehicle.group.add(exhaust);
            pad = buildPad(vehicle.total, data.vehicle.core.diameter);
            scene.add(vehicle.group, pad);
        }
        const nextBody = JSON.stringify([data.body, data.site, Boolean(land)]);
        if (nextBody !== bodyKey) {
            bodyKey = nextBody;
            if (planet) dispose(planet);
            const { id, radius, color } = data.body, earth = id === "Earth";
            const surface = id === "Sun" ? new THREE.MeshBasicMaterial({ color, transparent: true }) :
                new THREE.MeshLambertMaterial({ transparent: true, ...(earth && land ? { map: earthTexture() } : { color }) });
            planet = mesh(new THREE.SphereGeometry(radius, 96, 64), surface);
            if (earth) {
                const lat = THREE.MathUtils.degToRad(data.site.lat), lon = THREE.MathUtils.degToRad(data.site.lon);
                planet.quaternion.setFromUnitVectors(new THREE.Vector3(
                    Math.cos(lat) * Math.cos(lon), Math.sin(lat), -Math.cos(lat) * Math.sin(lon)), new THREE.Vector3(0, 1, 0));
            }
            planetSpin.add(planet);
            ground.material.color.set(earth ? "#5d6653" : color);
        }
    }

    function poseVehicle(frame) {
        const { group, stack, core, upper, fairing, payload, panels, legs, total, payloadBase, mount, legHeight, shape } = vehicle;
        const release = smooth(frame.release);
        group.visible = frame.phase !== "gone" && frame.burst < .15;
        group.rotation.z = -THREE.MathUtils.degToRad(frame.pitch);
        stack.position.y = mount - release * total * 1.5;
        stack.visible = frame.release < 1;
        core.position.y = -(frame.separation ** 2) * total * 2.5;
        core.rotation.x = frame.separation * .5;
        core.visible = frame.separation < 1;
        fairing.forEach((half, index) => {
            const side = index ? -1 : 1;
            half.position.x = side * release * total * .5;
            half.rotation.z = -side * release * 1.2;
        });
        payload.visible = frame.release > 0;
        payload.position.y = lerp(mount + payloadBase, legHeight, release);
        const cruising = ["transfer", "orbit"].includes(frame.phase);
        for (const panel of panels) panel.visible = cruising;
        const opened = smooth(frame.legs);
        for (const leg of legs) leg.rotation.z = lerp(Math.PI * .97, Math.PI / 5, opened);

        const separated = frame.separation > 0;
        const base = separated ? shape.core.height : 0;
        const span = lerp(total - base, vehicle.payloadSpan, release);
        const bottom = lerp(mount + base, legHeight, release);
        const active = frame.release > 0 ? shape.payload.diameter * .5 : (separated && upper ? shape.upper : shape.core).diameter;
        exhaust.position.y = bottom;
        const middle = lerp(mount + base + (total - base) / 2, legHeight + shape.payload.height / 2, release);
        centre.set(0, middle, 0).applyQuaternion(group.quaternion);
        return { span, active, top: middle + span * .35 };
    }

    function placeCamera(name, frame, { span, active, top }) {
        const altitude = frame.altitude * 1000, earth = data.body.id === "Earth";
        look.copy(centre);
        up.set(0, 1, 0);
        camera.fov = 42;
        if (name === "pad") {
            eye.set((earth ? -frame.downrange * 1000 : 0) + vehicle.total * 1.3, vehicle.total * .16 - altitude, vehicle.total * 2.5);
            const angle = 2 * Math.atan(span * .85 / eye.distanceTo(centre));
            camera.fov = THREE.MathUtils.clamp(THREE.MathUtils.radToDeg(angle), 1.5, 42);
        } else if (name === "onboard") {
            eye.set(0, top, active * 1.8 + span * .06).applyQuaternion(vehicle.group.quaternion);
            look.set(0, top - span * 3, 0).applyQuaternion(vehicle.group.quaternion);
            up.set(0, 0, -1);
            camera.fov = 70;
        } else if (name === "orbital") {
            eye.set(-span * 2.2, span * 1.7, span * 3.4).add(centre);
        } else {
            eye.set(span * .5, span * .12, span * 1.75).add(centre);
        }
        eye.y = Math.max(eye.y, -altitude + Math.min(1.5, span * .3));
        camera.position.copy(eye);
        camera.up.copy(up);
        camera.lookAt(look);
        camera.near = Math.max(.03, span * .02);
        camera.far = 150_000;
        return (eye.y + altitude) / 1000;
    }

    function draw(frame) {
        updateModels();
        const width = canvas.clientWidth, height = canvas.clientHeight;
        if (!width || !height) return;
        renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
        const ratio = renderer.getPixelRatio();
        if (canvas.width !== Math.floor(width * ratio) || canvas.height !== Math.floor(height * ratio)) {
            renderer.setSize(width, height, false);
        }
        const view = preferences.camera === "auto" ? frame.camera : preferences.camera;
        const focus = poseVehicle(frame);
        const cameraAltitude = placeCamera(view, frame, focus);
        camera.aspect = backdropCamera.aspect = width / height;
        camera.updateProjectionMatrix();
        backdropCamera.fov = camera.fov;
        backdropCamera.quaternion.copy(camera.quaternion);
        backdropCamera.updateProjectionMatrix();

        const { id, radius } = data.body, earth = id === "Earth";
        const scaleDown = Math.min(1, radius / 1700), altitude = frame.altitude * 1000;
        const darkness = earth ? smooth(cameraAltitude / 70) : 1;
        sky.lerpColors(daySky, space, darkness);
        stars.material.opacity = darkness;
        const away = smooth((cameraAltitude / scaleDown - 8) / 28);
        ground.visible = away < 1;
        ground.material.opacity = 1 - away;
        ground.scale.setScalar(90_000 * scaleDown);
        ground.position.set(0, -altitude - (earth ? .2 : 0), 0);
        pad.visible = earth && away < 1;
        pad.position.set(-frame.downrange * 1000, -altitude, 0);
        planetSpin.visible = away > 0;
        planetSpin.position.y = -(radius + cameraAltitude);
        planetSpin.rotation.z = frame.downrange / radius % (Math.PI * 2);

        const scale = height * ratio / (2 * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)));
        const thin = earth ? smooth(frame.altitude / 90) : 1;
        setParticles(exhaust, frame.throttle, focus.active * .32, focus.active * lerp(.9, 3.2, thin),
            Math.max(focus.span * .9, focus.active * 5) * lerp(1, .8, thin), scale);
        const dust = frame.release > 0 ? frame.throttle * clamp(1 - frame.altitude / .06) : 0;
        const launchSmoke = earth && !dust ? frame.smoke : 0, extent = dust ? focus.span : vehicle.total;
        smoke.position.set(dust ? 0 : -frame.downrange * 1000, -altitude, 0);
        setParticles(smoke, dust || launchSmoke, extent * .16, extent * 1.1, extent * .4, scale);
        burst.position.copy(centre);
        setParticles(burst, frame.burst < 1 ? frame.burst : 0, focus.span * .22, focus.span * 1.3, 0, scale);

        renderer.setClearColor(sky);
        renderer.clear();
        renderer.render(backdrop, backdropCamera);
        renderer.clearDepth();
        renderer.render(scene, camera);
        const outOfRange = view === "pad" && earth && Math.hypot(frame.altitude, frame.downrange) > PAD_RANGE_KM;
        const text = frame.phase === "gone" ? "El vehículo ya no está en seguimiento." :
            outOfRange ? "Vehículo fuera del alcance de la torre." : "";
        if (notice.textContent !== text) notice.textContent = text;
        notice.hidden = !text;
    }

    fetch(source.dataset.landUrl)
        .then(response => {
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            return response.json();
        })
        .then(points => { land = points; requestDraw(); })
        .catch(error => console.warn("No se pudo cargar el mapa terrestre de la cámara.", error));
    return draw;
}

let drawScene = null;

function render(now) {
    request = 0;
    const animated = online && data.warp > 0 && onScreen && !document.hidden && !reducedMotion.matches;
    if (animated) request = requestAnimationFrame(render);
    if (animated && now - lastDraw < FRAME_INTERVAL) return;
    if (animated) effectTime = (effectTime + Math.min(.1, (now - lastDraw) / 1000)) % 1000;
    lastDraw = now;
    const frame = currentFrame(now);
    updateReadout(frame);
    drawScene?.(frame);
}

function requestDraw() {
    if (!request) request = requestAnimationFrame(render);
}

root.querySelector(".launch-cameras").addEventListener("click", event => {
    const name = event.target.closest("button")?.dataset.camera;
    if (!name) return;
    selectCamera(name);
    savePreferences();
    requestDraw();
});
picker.addEventListener("change", () => {
    preferences.flight = feed.dataset.flight = picker.value;
    savePreferences();
});
feed.addEventListener("launch:sync", event => {
    root.hidden = !event.detail;
    if (!event.detail) return;
    // Una respuesta pedida antes de cambiar de vuelo ya no corresponde a la selección.
    if (feed.dataset.flight && event.detail.id !== feed.dataset.flight &&
        event.detail.flights.some(({ id }) => id === feed.dataset.flight)) return;
    data = event.detail;
    received = performance.now();
    online = true;
    updatePicker();
    requestDraw();
});
feed.addEventListener("orbit:offline", () => {
    online = false;
    requestDraw();
});
document.addEventListener("visibilitychange", requestDraw);
reducedMotion.addEventListener("change", requestDraw);
new ResizeObserver(requestDraw).observe(canvas);
new IntersectionObserver(([entry]) => {
    onScreen = entry.isIntersecting;
    requestDraw();
}).observe(canvas);

selectCamera(preferences.camera);
if (data.flights.some(({ id, active }) => id === preferences.flight && active)) {
    feed.dataset.flight = preferences.flight;
}
try {
    drawScene = createScene();
} catch (error) {
    console.warn("No se pudo iniciar la cámara de lanzamiento.", error);
    canvas.hidden = true;
    notice.textContent = "Este navegador no puede mostrar la vista 3D.";
    notice.hidden = false;
}
requestDraw();
