// The only integration with noVNC is attach(rfb) on its connect event.
import {readTree} from "./tree.js";
import {routeInput} from "./input.js";

const token = new URLSearchParams(location.hash.slice(1)).get("tree");
const sheet = document.createElement("link");
sheet.rel = "stylesheet";
sheet.href = new URL("./overlay.css", import.meta.url);
if (token) document.head.append(sheet);
const measure = document.createElement("canvas").getContext("2d");
measure.font = "100px Arial, sans-serif";
const containers = new Set(["application","window","frame","dialog","panel","pane","filler",
    "group","desktop frame","scroll pane","root pane","menu bar","tool bar","page tab list"]);

function position(el, x, y, w, h) {
    Object.assign(el.style, {left:x+"px", top:y+"px", width:w+"px", height:h+"px"});
}

function update(p, node, parent, text) {
    const [x, y, w, h] = node.bounds;
    position(p, x-parent[0], y-parent[1], w, h);
    const role = node.role === "check box" ? "checkbox" : node.role;
    p.dataset.role = role;
    p.toggleAttribute("data-lines", !!node.lines?.length);
    // Keep headings and links discoverable in the local accessibility tree.
    if (role === "link" || role === "heading") p.setAttribute("role", role);
    else p.removeAttribute("role");
    if (role === "heading") p.setAttribute("aria-level", node.level || 2);
    else p.removeAttribute("aria-level");
    const hint = [role === "checkbox" ? "Checkbox" : role];
    if (node.checked !== undefined) hint.push(node.checked ? "checked" : "unchecked");
    if (node.disabled) hint.push("disabled");
    if (node.expanded !== undefined) hint.push(node.expanded ? "expanded" : "collapsed");
    if (node.selected) hint.push("selected");
    if (node.name && node.name !== text) hint.push(node.name);
    p.setAttribute("aria-description", hint.join(", "));
    const letters = Array.from(text);
    const runs = node.lines?.length ? node.lines : [null];
    while (p.children.length > runs.length) p.lastChild.remove();
    runs.forEach((run, i) => {
        const span = p.children[i] || p.appendChild(document.createElement("span"));
        const line = run ? letters.slice(run[0],run[1]).join("") : text;
        if (span.textContent !== line) span.textContent = line;
        span.removeAttribute("style");
        const em = Math.max(0.01, measure.measureText(line).width / 100);
        const label = (role === "heading" || role === "text" && h <= 40) && !line.includes("\n");
        if (run || label) {
            const [,,left,top,width,height] = run || [0,0,x,y,w,h], font = height*0.75;
            position(span, left-x, top-y, em*font+0.5, height);
            span.style.fontSize = font+"px";
            span.style.lineHeight = height+"px";
            span.style.transform = "scaleX(" + width/(em*font) + ")";
        } else {
            position(span, 0, 0, w, h);
            if (line.includes("\n") || (h > 76 && text.length > 100)) {
                span.style.whiteSpace = "pre-wrap";
                span.style.fontSize = "16px";
            } else {
                span.style.fontSize = Math.min(26,h*0.65,w*0.96/em)+"px";
                span.style.lineHeight = h+"px";
                span.style.textAlign = "center";
            }
        }
    });
}

// One clipping plane per window. Even an inaccessible foreground window
// blocks hit testing on text underneath it, including across blank space.
function paint(layer, model) {
    const planes = new Map([...layer.children].map(el => [el.dataset.id,el]));
    const old = new Map([...layer.querySelectorAll("p")].map(el => [el.dataset.id,el]));
    const windows = new Map();
    let z = model.windows.length;
    for (const w of model.windows) {
        const el = planes.get(w.id) || layer.appendChild(document.createElement("div"));
        planes.delete(w.id);
        el.dataset.id = w.id;
        el.style.zIndex = z--;
        position(el, ...w.bounds);
        windows.set(w.id, {el, bounds:w.bounds, cursor:el.firstChild});
    }
    for (const el of planes.values()) el.remove();
    const parents = new Map(model.nodes.map(n => [n.id,n]));
    const child = new Map(model.nodes.map(n => [n.parent,n]));
    for (const n of model.nodes) {
        if (!n.bounds || n.offscreen || n.protected || containers.has(n.role)) continue;
        const text = n.text || n.value || n.name || n.description || "";
        const parent = parents.get(n.parent);
        // Browsers repeat link and heading labels in a nested text node.
        if (n.role === "document" && !n.text && child.has(n.id)) continue;
        if (parent?.bounds && ["link","heading","button"].includes(parent.role) &&
                (parent.text || parent.name) === text) continue;
        if (!text.trim()) continue;
        const win = windows.get(n.window);
        const p = old.get(n.id) || document.createElement("p");
        old.delete(n.id);
        p.dataset.id = n.id;
        p.dir = "auto";
        if (p !== win.cursor) win.el.insertBefore(p,win.cursor);
        win.cursor = p.nextSibling;
        // Headings can span the full column while the title uses a few words.
        const label = child.get(n.id);
        const shape = n.role === "heading" && label?.bounds && label.name === text
            ? {...n, bounds:label.bounds} : n;
        const key = JSON.stringify([shape,win.bounds]);
        if (p.layoutKey !== key) {
            p.layoutKey = key;
            update(p,shape,win.bounds,text);
            p.style.zIndex = Math.round(1e8 / Math.max(1,n.bounds[2]*n.bounds[3]));
        }
    }
    for (const el of old.values()) el.remove();
}

export function attach(rfb) {
    history.replaceState(null, "", location.pathname);
    if (!token) return;
    const stage = document.getElementById("noVNC_container");
    const canvas = stage.querySelector("canvas");
    const layer = stage.appendChild(document.createElement("div"));
    const status = stage.appendChild(document.createElement("div"));
    layer.id = "accessibility-tree";
    layer.setAttribute("role", "group");
    layer.setAttribute("aria-label", "Text on the remote screen");
    status.id = "tree-status";
    status.setAttribute("role","status");
    const life = new AbortController();
    const {signal} = life;
    let screen, socket, retry;
    routeInput(stage, canvas, layer, signal);

    function align() {
        layer.style.cursor = canvas.style.cursor;
        if (!screen) return;
        const {width:w,height:h} = screen;
        const c = canvas.getBoundingClientRect(), s = stage.getBoundingClientRect();
        layer.hidden = canvas.width !== w || canvas.height !== h || !c.width || !c.height;
        position(layer,c.left-s.left+stage.scrollLeft,c.top-s.top+stage.scrollTop,w,h);
        layer.style.transform = "scale(" + c.width/w + "," + c.height/h + ")";
        status.textContent = layer.hidden ? "Waiting for matching screen size" :
            screen.limited ? "Some app text is unavailable" : "";
    }

    function draw(model, focusOnly) {
        if (!focusOnly) {
            screen = model;
            paint(layer,model);
            align();
        }
        for (const p of layer.querySelectorAll("p")) p.toggleAttribute("data-focused", p.dataset.id === model.focus);
    }

    function clear(paused = false) {
        screen = null;
        layer.replaceChildren();
        status.textContent = paused ? "Text paused. Move the pointer or unlock the remote desktop." :
            "Waiting for remote text";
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
    resolution.observe(canvas, {attributes:true, attributeFilter:["width", "height", "style"]});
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
