// websockify can split a single JSON line across many binary messages.
function require(ok) {
    if (!ok) throw new Error("Invalid accessibility update");
}

function bounds(box) {
    require(Array.isArray(box) && box.length === 4 &&
        box.every(i => Number.isSafeInteger(i) && Math.abs(i) <= 100000));
    require(box[2] > 0 && box[3] > 0);
}

function validate(frame, nodes) {
    const ids = new Set(), layers = new Set();
    require([frame.width,frame.height].every(v => Number.isInteger(v) && v > 0 && v <= 32768));
    require(nodes.length <= 5000 && frame.windows.length <= 5000);
    for (const w of frame.windows) {
        bounds(w.bounds);
        require(typeof w.id === "string" && !layers.has(w.id));
        layers.add(w.id);
    }
    for (const node of nodes) {
        require(typeof node.id === "string" && node.id && !ids.has(node.id));
        require(node.parent === null || ids.has(node.parent));
        ids.add(node.id);
        require(typeof node.role === "string" && node.role.length < 256);
        if (node.bounds) {
            bounds(node.bounds);
            require(layers.has(node.window));
        }
        for (const field of ["text","value","name","description"]) {
            if (node[field] !== undefined) require(typeof node[field] === "string" && node[field].length <= 131072);
        }
        if (!node.lines) continue;
        require(node.bounds && node.lines.length <= 512 && !node.protected);
        const length = Array.from(node.text || "").length;
        let end = 0;
        for (const [a,b,...box] of node.lines) {
            require(Number.isInteger(a) && Number.isInteger(b) && end <= a && a < b && b <= length);
            bounds(box);
            end = b;
        }
    }
}

export function readTree(socket, draw, clear) {
    const decoder = new TextDecoder("utf-8", {fatal:true});
    let buffer = "", model = null, deadline = setTimeout(expire, 6000);

    function expire() {
        socket.onmessage = null;
        clear();
        socket.close();
    }

    function accept(frame) {
        if (frame.type === "clear") {
            model = null;
            clearTimeout(deadline);
            deadline = setTimeout(expire, 6000);
            return clear(true);
        }
        if (frame.type === "focus") {
            // Focus alone never moves a hit target or extends the tree lifetime.
            if (model) draw({...model, focus:frame.id}, true);
            return;
        }
        require(Number.isSafeInteger(frame.rev) && frame.rev > (model?.rev ?? 0));
        let nodes;
        if (frame.type === "tree") {
            nodes = frame.nodes;
        } else {
            require(frame.type === "patch" && model && frame.base === model.rev && frame.rev === frame.base+1);
            const index = new Map(model.nodes.map(n => [n.id,n]));
            for (const n of frame.changes) index.set(n.id,n);
            nodes = frame.order ? frame.order.map(id => index.get(id)) : [...index.values()];
        }
        validate(frame, nodes);
        model = {width:frame.width, height:frame.height, rev:frame.rev, windows:frame.windows,
                 nodes, focus:frame.focus, limited:frame.limited};
        clearTimeout(deadline);
        deadline = setTimeout(expire, 3500);
        draw(model, false);
    }

    socket.binaryType = "arraybuffer";
    socket.onmessage = event => {
        if (socket.readyState !== WebSocket.OPEN) return;
        try {
            buffer += decoder.decode(event.data, {stream:true});
            const lines = buffer.split("\n");
            buffer = lines.pop();
            require(buffer.length <= 8*1024*1024);
            for (const line of lines) {
                require(line.length <= 8*1024*1024);
                accept(JSON.parse(line));
            }
        } catch {
            expire();
        }
    };
    socket.onclose = () => {
        clearTimeout(deadline);
        clear();
    };
}
