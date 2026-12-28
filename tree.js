// A websockify message can split a line or carry several lines. Only publish
// complete, validated states. A missing patch requires a fresh connection.
function check(ok) {
    if (!ok) throw new Error("Invalid accessibility update");
}

function inside(box, parent) {
    check(Array.isArray(box) && box.length === 4 && box.every(Number.isSafeInteger));
    const [x, y, width, height] = box;
    check(width > 0 && height > 0 && x >= parent[0] && y >= parent[1]);
    check(x + width <= parent[0] + parent[2] && y + height <= parent[1] + parent[3]);
}

function validate(nodes) {
    check(Array.isArray(nodes) && nodes.length > 0 && nodes.length <= 64);
    const screen = nodes[0].box;
    check(screen[0] === 0 && screen[1] === 0 && nodes[0].role === "window");
    for (const [i, node] of nodes.entries()) {
        check(node.id === i && !node.protected && !node.offscreen);
        check(i === 0 ? node.parent === null :
            Number.isInteger(node.parent) && node.parent >= 0 && node.parent < i && node.role !== "window");
        inside(node.box, i ? nodes[node.parent].box : [0, 0, 32768, 32768]);
        if (i) check(["window", "group"].includes(nodes[node.parent].role));
        if (["window", "group"].includes(node.role)) {
            check(node.text === undefined);
            continue;
        }
        if (node.role === "checkbox") check(typeof node.checked === "boolean");
        check(["label", "checkbox", "button"].includes(node.role));
        check(typeof node.text === "string" && node.text.length <= 4096);
        const length = Array.from(node.text).length;
        let end = 0;
        for (const [a, b, ...box] of node.lines ?? []) {
            check(Number.isInteger(a) && Number.isInteger(b) && end <= a && a < b && b <= length);
            inside(box, node.box);
            end = b;
        }
    }
}

export function readTree(socket, draw, clear) {
    const decoder = new TextDecoder("utf-8", {fatal: true});
    let buffer = "", nodes = [], rev = 0, deadline = setTimeout(expire, 3500);

    function expire() {
        socket.onmessage = null;
        clear();
        socket.close();
    }

    function accept(frame) {
        const {type, focus} = frame;
        if (type === "clear") {
            nodes = [];
            return clear();
        }
        check(Number.isSafeInteger(frame.rev));
        if (type === "tree") {
            check(frame.rev > rev);
            nodes = frame.nodes;
        } else if (type === "patch") {
            check(nodes.length && frame.rev === rev + 1 && Array.isArray(frame.changes));
            for (const node of frame.changes) {
                const old = nodes[node.id];
                check(old && node.role === old.role && node.parent === old.parent);
                nodes[node.id] = node;
            }
        } else {
            check(type === "focus" && nodes.length && frame.rev === rev);
        }
        if (type !== "focus") {
            validate(nodes);
            rev = frame.rev;
            clearTimeout(deadline);
            deadline = setTimeout(expire, 3500);
        }
        check(focus === null || (Number.isInteger(focus) && nodes[focus]));
        draw(nodes, focus, type);
    }

    socket.binaryType = "arraybuffer";
    socket.onmessage = event => {
        if (socket.readyState !== WebSocket.OPEN) return;
        try {
            buffer += decoder.decode(event.data, {stream: true});
            check(buffer.length <= 131072);
            const lines = buffer.split("\n");
            buffer = lines.pop();
            for (const line of lines) accept(JSON.parse(line));
        } catch {
            expire();
        }
    };
    socket.onclose = () => {
        clearTimeout(deadline);
        clear();
    };
}
