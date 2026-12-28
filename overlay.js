// The only integration with the viewer is attach(rfb) on noVNC's connect event.
import {readTree} from "./tree.js";
import {routeInput} from "./input.js";

const token = new URLSearchParams(location.hash.slice(1)).get("tree");
const sheet = document.createElement("link");
sheet.rel = "stylesheet";
sheet.href = new URL("./overlay.css", import.meta.url);
if (token) document.head.append(sheet);
const measure = document.createElement("canvas").getContext("2d");
measure.font = "100px sans-serif";

function position(el, x, y, w, h) {
    Object.assign(el.style, {left:x+"px", top:y+"px", width:w+"px", height:h+"px"});
}

// Use real, hit-testable text. The image underneath still supplies the pixels.
function paragraph(node) {
    const p = document.createElement("p");
    p.dir = "auto";
    p.dataset.role = node.role;
    // These are reading targets. Keyboard focus belongs to the remote app.
    if (node.role === "checkbox") {
        p.setAttribute("aria-description", node.checked ? "Checkbox, checked" : "Checkbox, unchecked");
    }
    if (node.role === "button") p.setAttribute("aria-description", "Button");
    const [x, y, w, h] = node.box;
    position(p, x, y, w, h);
    const letters = Array.from(node.text);
    for (const run of node.lines ?? [null]) {
        const span = p.appendChild(document.createElement("span"));
        span.textContent = run ? letters.slice(run[0], run[1]).join("") : node.text;
        const em = Math.max(0.01, measure.measureText(span.textContent).width / 100);
        if (run) {
            const [, , left, top, width, height] = run;
            const font = height * 0.75;
            position(span, left-x, top-y, em*font+0.5, height);
            span.style.fontSize = font + "px";
            span.style.lineHeight = height + "px";
            span.style.transform = "scaleX(" + width/(em*font) + ")";
        } else {
            position(span, 0, 0, w, h);
            span.style.fontSize = Math.min(26, h*0.65, w*0.96/em) + "px";
            span.style.lineHeight = h + "px";
            span.style.textAlign = "center";
        }
    }
    return p;
}

export function attach(rfb) {
    if (!token) return;
    history.replaceState(null, "", location.pathname);
    const stage = document.getElementById("noVNC_container");
    const canvas = stage.querySelector("canvas");
    const layer = stage.appendChild(document.createElement("div"));
    const status = stage.appendChild(document.createElement("div"));
    layer.id = "accessibility-tree";
    layer.setAttribute("role", "group");
    layer.setAttribute("aria-label", "Text on the remote screen");
    status.id = "tree-status";
    status.setAttribute("role", "status");
    const life = new AbortController();
    const {signal} = life;
    const items = new Map();
    let screen, socket, retry;
    routeInput(stage, canvas, layer, signal);

    function align() {
        if (!screen) return;
        const [, , w, h] = screen;
        const c = canvas.getBoundingClientRect(), s = stage.getBoundingClientRect();
        layer.hidden = canvas.width !== w || canvas.height !== h || !c.width || !c.height;
        position(layer, c.left-s.left, c.top-s.top, w, h);
        layer.style.transform = "scale(" + c.width/w + "," + c.height/h + ")";
        status.textContent = layer.hidden ? "Waiting for matching screen size" : "";
    }

    function draw(nodes, focus, kind) {
        if (kind === "tree") {
            items.clear();
            layer.replaceChildren();
        }
        screen = nodes[0].box;
        for (const n of nodes) {
            if (n.text === undefined) continue;
            const old = items.get(n.id);
            if (old?.node !== n) {
                const el = paragraph(n);
                if (old) old.el.replaceWith(el);
                else layer.append(el);
                items.set(n.id, {node:n, el});
            }
            items.get(n.id).el.toggleAttribute("data-focused", n.id === focus);
        }
        align();
    }

    function clear() {
        screen = null;
        layer.replaceChildren();
        items.clear();
        status.textContent = "Waiting for remote text";
    }

    function connect() {
        if (signal.aborted || document.hidden || socket) return;
        const url = new URL("/access", location.href);
        url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
        url.searchParams.set("token", token);
        socket = new WebSocket(url);
        readTree(socket, draw, clear);
        socket.addEventListener("close", () => {
            socket = null;
            if (!signal.aborted) retry = setTimeout(connect, 700);
        });
    }

    const size = new ResizeObserver(align);
    size.observe(canvas);
    size.observe(stage);
    const resolution = new MutationObserver(align);
    resolution.observe(canvas, {attributes:true, attributeFilter:["width", "height"]});
    document.addEventListener("visibilitychange", () => {
        if (document.hidden) { clear(); socket?.close(); }
        else connect();
    }, {signal});
    function stop() {
        life.abort();
        clearTimeout(retry);
        socket?.close();
        size.disconnect();
        resolution.disconnect();
        layer.remove();
        status.remove();
    }
    rfb.addEventListener("disconnect", stop);
    window.addEventListener("pagehide", stop, {signal});
    clear();
    connect();
}
