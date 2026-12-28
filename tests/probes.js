// Simulate a slow picture or a stalled text stream in the browser.
window.gate = {rfb:[], paused:'', lost:0, forwarded:0, keyBalance:0, sockets:{}};
window.WebSocket = new Proxy(WebSocket, {
    construct(target,args) {
        const ws = Reflect.construct(target,args);
        const name = new URL(args[0]).pathname === '/websockify' ? 'rfb' : 'access';
        gate.sockets[name] = ws;
        ws.addEventListener('message', e => {
            if (name === 'rfb' && gate.paused === 'rfb') {
                e.stopImmediatePropagation();
                gate.rfb.push(e.data);
            }
            if (name === 'access' && gate.paused === 'access') {
                e.stopImmediatePropagation();
                gate.lost++;
            }
        });
        const nativeSend = ws.send.bind(ws);
        ws.send = data => {
            // Count input messages only, excluding framebuffer requests. Never
            // collect keysyms, coordinates or any application data.
            if (name === 'rfb' && gate.count) {
                const msg = data instanceof ArrayBuffer ? new Uint8Array(data) : data;
                if (msg[0] === 4) gate.keyBalance += msg[1] ? 1 : -1;
                if (msg[0] === 255) gate.keyBalance += msg[3] ? 1 : -1;
                if (msg[0] === 4 || msg[0] === 255 || (msg[0] === 5 && (msg[1]&1))) gate.forwarded++;
            }
            nativeSend(data);
        };
        return ws;
    }
});
gate.resume = () => {
    gate.paused = '';
    for (const data of gate.rfb.splice(0)) {
        gate.sockets.rfb.dispatchEvent(new MessageEvent('message', {data}));
    }
};
gate.pixels = () => {
    const c = document.querySelector('#noVNC_container canvas');
    const data = c.getContext('2d').getImageData(55,202,200,42).data;
    return data.reduce((acc,n) => (acc * 33 + n) >>> 0, 0);
};

window.misses = points => {
    const c = document.querySelector('#noVNC_container canvas');
    const r = c.getBoundingClientRect();
    const failures = [];
    for (const [x,y,expected,kind] of points) {
        const dx = r.left+x*r.width/c.width, dy = r.top+y*r.height/c.height;
        const hit = document.elementFromPoint(dx,dy);
        const range = document.caretRangeFromPoint(dx,dy);
        if (!hit?.closest('#accessibility-tree p') || !range) {
            failures.push([expected,'no target']); continue;
        }
        if (kind === 'button') {
            if (hit.closest('p').textContent !== expected) failures.push([expected,'wrong button']);
            continue;
        }
        const node = range.startContainer, at = range.startOffset;
        const words = [...node.textContent.matchAll(/[^\s]+/gu)];
        const word = words.find(w => w.index <= at && at <= w.index+w[0].length);
        if (word?.[0] !== expected) failures.push([expected,word?.[0]]);
    }
    return failures;
};
