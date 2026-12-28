// noVNC owns the keyboard and mouse. Defer modifier key presses just long
// enough to distinguish a local Magnifier gesture from an ordinary shortcut.
export function routeInput(stage, canvas, overlay, signal) {
    const pending = new Map();
    let reserved = false, blocked = false, rightAlt = false;

    function flush() {
        for (const down of pending.values()) canvas.dispatchEvent(new KeyboardEvent("keydown", down));
        pending.clear();
    }

    function key(event) {
        if (!event.isTrusted) return;
        const down = event.type === "keydown", code = event.code;
        if (code === "AltRight") rightAlt = down;
        if (!["ControlLeft", "ControlRight", "AltLeft"].includes(code)) {
            if (down) flush();
            return;
        }
        // A repeat after Ctrl+wheel must not swallow a keyup owed to noVNC.
        if (down && event.repeat) {
            event.stopImmediatePropagation();
            event.preventDefault();
            return;
        }
        if (down) {
            pending.set(code, event);
            reserved = event.ctrlKey && event.altKey && !rightAlt;
        } else if (pending.has(code)) {
            if (!reserved) {
                flush();
                return;
            }
            pending.delete(code);
        } else return;
        event.stopImmediatePropagation();
        event.preventDefault();
    }

    function pointer(event) {
        const reading = event.ctrlKey && event.altKey && !rightAlt && !event.getModifierState("AltGraph");
        if (event.type === "pointerdown") blocked = event.button === 0 && reading;
        if (event.type === "pointercancel") blocked = false;
        if ((reading || blocked) && (event.button === 0 || event.type.endsWith("move"))) {
            event.preventDefault();
            event.stopImmediatePropagation();
            if (event.type === "click" || (event.type.endsWith("move") && !event.buttons)) blocked = false;
            return;
        }
        if (event.type === "pointerdown" || event.type === "wheel") flush();
        if (!overlay.contains(event.target) || event.type.startsWith("pointer")) return;

        // Replay on the real canvas, where stock noVNC handles scaling and drag.
        event.preventDefault();
        event.stopPropagation();
        canvas.dispatchEvent(new event.constructor(event.type, event));
    }

    const options = {capture:true, passive:false, signal};
    for (const type of ["keydown", "keyup"]) canvas.addEventListener(type, key, options);
    for (const type of ["pointerdown", "pointerup", "pointercancel", "mousedown", "mouseup", "mousemove",
                        "click", "dblclick", "contextmenu", "wheel", "touchstart", "touchmove", "touchend"]) {
        stage.addEventListener(type, pointer, options);
    }
    canvas.addEventListener("blur", () => {
        pending.clear();
        blocked = rightAlt = reserved = false;
    }, {signal});
}
