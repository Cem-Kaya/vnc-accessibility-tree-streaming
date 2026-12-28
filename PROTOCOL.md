# How AccessibilityTree works

[Run the demo](README.md#try-the-sample) · [Verify the result](TESTING.md)

## Two independent connections

The client connects to the same desktop twice. It can display a VNC frame while an application is still answering an accessibility query.

- **Picture and input** use ordinary Remote Framebuffer (RFB) traffic through noVNC and websockify.
- **Text** uses a second WebSocket. The remote provider asks applications for their accessibility data. The relay sends visible labels, text, state and geometry to the browser. The browser reads this channel and never sends desktop actions through it.

[The launcher](demo/run.py) gives websockify a random token for each route, checks the WebSocket origin and listens on `127.0.0.1`. The accessible link contains both tokens. The VNC-only link contains just the picture and input token. A remote viewer can tunnel the same port over SSH. Treat either link as desktop access.

## The noVNC hook

The launcher copies the installed noVNC files into a temporary directory. It adds this import at the start of `app/ui.js` and the listener immediately after noVNC registers `UI.connectFinished`.

```js
import { attach } from '../overlay.js';
UI.rfb.addEventListener("connect", () => attach(UI.rfb));
```

The [overlay](overlay.js) creates text at the corresponding positions in the browser document, accounting for the canvas scale, wrapped lines and overlapping windows. It exposes headings, links and some control states. [The input handler](input.js) reserves Ctrl + left Alt + left-click for local reading. An ordinary click still reaches noVNC.

The VNC-only link skips the text connection and overlay. When the accessible tab is hidden, it clears its text and closes the text connection. Returning to the tab requests fresh data. If the text stream stalls, the picture can keep updating.

## From applications to the browser

[Linux](linux.py) combines AT-SPI with [X11 window order and clipping](screen.py). [Windows](windows/reader.cpp) enumerates the signed-in console’s visible windows and reads UI Automation. Both providers use remote screen coordinates. Applications control which content they expose.

[The relay](collector.py) shares a provider across viewers. A new viewer receives a full tree. Later scans can send changed nodes. If a viewer falls behind, the relay can replace queued changes with a full snapshot. A focus event can arrive independently of the next scan.

## Wire example

Each line below is a complete UTF-8 JSON object terminated by a newline. A WebSocket message may contain several lines or only part of one. The example sends a button, reports focus, changes its label and finally clears the tree.

```jsonl
{"type":"tree","rev":1,"width":800,"height":600,"windows":[{"id":"w","bounds":[10,10,600,400]}],"nodes":[{"id":"a","parent":null,"window":"w","role":"button","name":"Next","bounds":[45,80,90,40]}],"focus":null}
{"type":"focus","id":"a"}
{"type":"patch","base":1,"rev":2,"width":800,"height":600,"windows":[{"id":"w","bounds":[10,10,600,400]}],"changes":[{"id":"a","parent":null,"window":"w","role":"button","name":"Finish","bounds":[45,80,90,40]}],"focus":"a"}
{"type":"clear"}
```

- `tree` replaces the model. IDs are strings. Parents precede children. Windows are ordered front to back. Bounds give left, top, width and height in remote screen pixels. Each optional `lines` entry gives a start offset, an exclusive end offset and the four bounds of that text run. Offsets count Unicode code points.
- `focus` identifies the focused control without moving browser focus. It does not extend the lifetime of a snapshot.
- `patch` requires the current `base` and the next revision. Each change replaces a node by ID. When present, `order` lists all surviving IDs in their new order. An empty patch confirms a fresh scan.
- `clear` removes the text. The [client](tree.js) also clears stale, invalid or disconnected state. The overlay hides while the dimensions of the picture and the model disagree.

## Limits and privacy

The providers skip controls identified as passwords and pause on detected locks or secure desktops. Detection depends on the application and platform. An ordinary text label can still contain sensitive information. Protect the text channel as carefully as the desktop. The demo stores no transcript or recording.

Each scan is bounded to 5,000 nodes. Custom drawings, elevated windows, virtualized content and unusual window managers can leave gaps. The overlay supports reading and exposes selected semantics. It does not implement every native accessibility action.

## Proposed extension

`AccessibilityTree` is a working name. The prototype has no RFB negotiation or registered encoding number. One possible future design would use [RFB SetEncodings](https://www.rfc-editor.org/rfc/rfc6143.html#section-7.5.2) to advertise support. Both endpoints would need to agree on the capability and bind an encrypted, separately authorized text stream to the same desktop session. A viewer without support could continue using ordinary RFB.
