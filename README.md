# VNC Accessibility Tree Streaming

You can see **Next passage** on a remote desktop. Can your local screen reader tell you what it says *before* you click it?

A VNC viewer normally paints the remote screen onto a canvas. The browser sees a picture where the remote app has a paragraph, a checkbox and two buttons. This demo sends their text and positions separately. The viewer places real browser text over the corresponding pixels, ready for the reader under your pointer. There is no reading mode to turn on.

**`AccessibilityTree` is the proposed name for a future VNC capability.** This prototype uses a second WebSocket. It makes no changes to RFB, the protocol VNC uses, and claims no [registered encoding number](https://www.iana.org/assignments/rfb/).

## Try it

The example runs on Linux. It creates a private display with a three-page GTK story. Tested on Ubuntu 26.04 with TigerVNC 1.15, noVNC 1.6 and websockify 0.13.

```sh
sudo apt install novnc tigervnc-standalone-server python3-websockify dbus-daemon \
  at-spi2-core python3-gi gir1.2-atspi-2.0 gir1.2-gtk-3.0 xauth x11-utils
/usr/bin/python3 demo/run.py
```

1. Open the printed link in Chrome. Keep it private. It grants access to the sample screen and text until the demo stops.
2. With Windows Magnifier running, hold **Ctrl+Alt** and left-click the story, then **Next passage**. You should hear the text. The story should stay on page one.
3. Left-click **Next passage** normally. The story should advance once. Try reading the new paragraph or the other button without moving keyboard focus.
4. Stop the demo with **Ctrl+C** in its terminal. To reopen a tab before stopping, use the original printed link.

For a Windows browser on another computer, forward the port over an existing SSH connection. If the link uses port 45678, run `ssh -N -L 127.0.0.1:45678:127.0.0.1:45678 user@linux-host` on Windows, substituting the actual port in both places. Open the same link on Windows. Keep the tunnel open while reading.

## How it works

- **Picture and input.** [TigerVNC](https://tigervnc.org/doc/Xvnc.html) serves the sample display. [websockify](https://github.com/novnc/websockify) connects its Unix socket to the regular [noVNC](https://github.com/novnc/noVNC/tree/v1.6.0) web client.
- **Text.** [collector.py](collector.py) reads the sample app through AT-SPI, Linux's accessibility interface. It sends a tree and then small updates through a second socket. A slow picture never blocks a text update in the viewer. The two may briefly show different moments.
- **Reading.** [tree.js](tree.js) checks each update. [overlay.js](overlay.js) maps the remote text onto the scaled canvas and preserves unchanged paragraphs. [input.js](input.js) keeps the reading gesture local and sends ordinary input through noVNC.

[The launcher](demo/run.py) makes a temporary copy of the installed viewer. It adds just two lines to `app/ui.js`, one among the imports and one directly after the existing connect listener.

```js
import { attach } from '../overlay.js';
UI.rfb.addEventListener("connect", () => attach(UI.rfb));
```

The stock page, RFB implementation and server stay intact. To see the baseline, open a copy of the printed link with the final `&tree=…` portion removed.

## Messages on the text connection

websockify routes the two connections using separate random tokens. The text connection carries UTF-8 JSON, one object per newline. A WebSocket message can contain several lines or part of one. Here is a small example.

```jsonl
{"type":"tree","rev":1,"nodes":[{"id":0,"parent":null,"role":"window","box":[0,0,1120,640]},{"id":1,"parent":0,"role":"button","box":[850,526,215,59],"text":"Next passage"}],"focus":null}
{"type":"focus","rev":1,"focus":1}
{"type":"patch","rev":2,"changes":[{"id":1,"parent":0,"role":"button","box":[850,526,215,59],"text":"Finish"}],"focus":1}
{"type":"clear","rev":2}
```

- `tree` replaces everything. IDs are array indexes. Parents precede children. Each `box` is `[left, top, width, height]` in remote screen pixels. A label can include `lines` with `[start, end, left, top, width, height]` for each line. Offsets count Unicode code points and exclude the end.
- `focus` refers to the current revision. It can arrive immediately and never moves browser focus.
- `patch` advances the revision by one. Each changed node replaces its previous entry. An empty list confirms a fresh scan. A new layout can always send a full tree.
- `clear` removes the text. An invalid update, missing revision, disconnect or 3.5 seconds without a fresh scan also removes it. While VNC is connected, the viewer retries the text connection independently.

## What does the text cost?

In one local Chrome run, the ten-node tree took 1,031 bytes. A page turn used 366–379 bytes for the two changed labels. A focus message took 35 bytes and an idle confirmation took 48 bytes. These are JSON payloads including the newline, before transport overhead.

Across 32 page turns, the median time from mouse release in Chrome to the updated paragraph entering the browser document was 19.5 ms. This measures the sample app on loopback. Network delays, screen reader speech and larger desktops will vary.

## Limits and verification

The demo binds to loopback, checks the WebSocket origin and uses a separate X display and session bus. Its collector only reads the sample process. The example covers visible labels, buttons, a checkbox and focus in one window. It does not expose a general desktop, run a Windows collector or implement remote accessibility actions. Line positions approximate individual glyphs. Speech comes from your local reader.

For a future RFB extension, a client could advertise `AccessibilityTree` through [SetEncodings](https://www.rfc-editor.org/rfc/rfc6143.html#section-7.5.2). Both ends would need to agree on a version, authorize access to text, and bind a separate encrypted channel to the same session. Other clients could continue using ordinary VNC.

To run the browser test, install Google Chrome and `python3-venv`, then run from the repository root.

```sh
/usr/bin/python3 -m venv .venv
.venv/bin/python -m pip install playwright==1.57.0
env -u DISPLAY .venv/bin/python tests/browser.py
```

[The test](tests/browser.py) checks the browser accessibility tree and actual pointer targets against independent GTK word and control positions at five window sizes. It also stalls each connection separately and checks recovery. The final listening check requires Windows Magnifier.
