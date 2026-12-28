# VNC Accessibility Tree Streaming

A VNC client can show every pixel of a desktop while a local screen reader sees only a canvas. That makes even a simple task hard. How do you read a link or the next button before you click it?

This prototype puts real text at the matching positions over stock noVNC. Open the viewer and use **Windows Magnifier’s Ctrl+Alt+left-click** on a word, a button or a menu. You can read an unfocused window. A regular click still goes to the remote desktop. The text channel starts automatically.

**AccessibilityTree** is a proposed capability name. The prototype uses a separate WebSocket alongside ordinary VNC. It has no assigned RFB encoding number. Both Linux and Windows desktops use the same web client.

## Start on Linux

The launcher runs on Linux and binds only to loopback. The browser can run on Windows or Linux. Tested with noVNC 1.6, TigerVNC 1.15 and websockify 0.13.

```sh
sudo apt install novnc python3-websockify tigervnc-scraping-server \
  python3-xlib python3-cairo python3-gi gir1.2-atspi-2.0 at-spi2-core
```

### Share your full X11 desktop

Run this from the desktop session you want to share. Enable the desktop's accessibility support and restart any apps that started without it.

```sh
/usr/bin/python3 demo/run.py --desktop
```

Open the printed link. Try a text editor beside a calculator. Read a sentence while the calculator has focus, open a menu, then cover part of the editor. The visible window should own the text under the pointer. This mode shares control of your real desktop.

### Try a private sample first

You can also run a GTK story in its own virtual display and session bus. It uses the same collector and client.

```sh
sudo apt install tigervnc-standalone-server dbus-daemon gir1.2-gtk-3.0 xauth x11-utils
/usr/bin/python3 demo/run.py
```

Read **Next passage** with Ctrl+Alt+left-click. The page should stay put. A normal click should advance it once.

### View from another computer

Keep the printed link private. It grants access to both control and text until you stop the launcher with Ctrl+C. To access the local viewer from another computer, forward the printed port over an existing SSH connection. For example, if the port is 45678, run this on the viewing computer and open the original link there.

```sh
ssh -N -L 127.0.0.1:45678:127.0.0.1:45678 user@linux-host
```

Use the original link to reconnect. The viewer removes its access tokens from the address bar after connecting. Never expose the loopback service or a raw VNC port to the public internet.

## Share a Windows desktop

Use a Windows VNC server that captures the primary display of the signed-in console, plus Windows OpenSSH Server. The VNC server may keep its normal authentication. The text channel uses SSH and a local named pipe. These steps assume an existing authorized SSH alias called `windows-pc` with a verified host key and key-based login to the same account that owns the desktop.

1. On Linux, install `g++-mingw-w64-x86-64-posix` and `openssh-client`. Use a recent MinGW-w64 with UI Automation headers. Build the two helpers with `./windows/build.sh build`.
2. Copy `reader.exe` and `stream.exe` together into `%USERPROFILE%\AccessibilityTree` on Windows. Run **reader.exe** in the signed-in desktop once per sign-in. It waits for a relay connection. End it through Task Manager to stop sharing text.
3. Forward the Windows VNC port to the Linux launcher. If the server listens on Windows loopback port 5900, leave `ssh -N -L 127.0.0.1:5905:127.0.0.1:5900 windows-pc` running.
4. On Linux, run `/usr/bin/python3 demo/run.py --windows windows-pc --rfb-port 5905`. Open the printed link. The launcher connects to the forwarded VNC port and runs the matching relay over SSH on demand.

The Windows reader enumerates visible windows in front-to-back order. It uses UI Automation to collect names, values, states and visible text. For wrapped browser text, it requests line rectangles from the document provider. The Linux reader uses X11 stacking and AT-SPI, including window-relative coordinates from GTK 4.

## How the two connections work

- **Picture and input** travel through the installed [noVNC](https://github.com/novnc/noVNC) client and [websockify](https://github.com/novnc/websockify). On Linux, [TigerVNC](https://tigervnc.org/) supplies the desktop.
- **Text** comes from [Linux AT-SPI](linux.py) or [Windows UI Automation](windows/reader.cpp). The [relay](collector.py) shares one reader across viewers. It sends an initial tree and then changed nodes or a fresh snapshot. A slow viewer can skip intermediate updates.
- **Reading** happens locally. [tree.js](tree.js) checks incoming messages. [overlay.js](overlay.js) keeps stable text elements aligned with the scaled picture, including overlapping windows. [input.js](input.js) keeps the Magnifier gesture local and routes ordinary input to noVNC.

The [launcher](demo/run.py) adds just two lines to a temporary copy of noVNC's `app/ui.js`, one with the imports and one after its connect listener.

```js
import { attach } from '../overlay.js';
UI.rfb.addEventListener("connect", () => attach(UI.rfb));
```

The picture and text can arrive at different times. The picture remains usable if text stops. To try ordinary VNC alone, remove the final `&tree=…` portion of the printed link before opening it. The installed VNC programs stay unchanged.

## Text protocol

The text connection carries UTF-8 JSON, one object per newline. WebSocket messages can split a line or contain several. A small example follows.

```jsonl
{"type":"tree","rev":1,"width":800,"height":600,"windows":[{"id":"w","bounds":[10,10,600,400]}],"nodes":[{"id":"a","parent":null,"window":"w","role":"button","name":"Next","bounds":[45,80,90,40]}],"focus":null}
{"type":"focus","id":"a"}
{"type":"patch","base":1,"rev":2,"width":800,"height":600,"windows":[{"id":"w","bounds":[10,10,600,400]}],"changes":[{"id":"a","parent":null,"window":"w","role":"button","name":"Finish","bounds":[45,80,90,40]}],"focus":"a"}
{"type":"clear"}
```

- A `tree` replaces the model. IDs are strings. Parents precede children. Windows are listed front to back. Bounds are left, top, width and height in remote screen pixels. Optional `lines` contain a start offset, exclusive end offset and the four bounds for each run. Offsets count Unicode code points.
- A `focus` message identifies a control without taking browser focus. A `patch` names its base revision and replaces changed nodes by ID. When present, `order` lists every surviving ID in the new order. An empty patch confirms a fresh scan.
- A `clear` removes the text. The client discards stale or malformed updates, mismatched revisions and disconnected trees. The overlay hides if screen dimensions disagree. Local software can consume this same authorized, read-only stream.

## Boundaries

The stream contains private app text. Protect both channels like the desktop itself. Providers skip controls marked as passwords and suspend on detected locks or secure desktops. An app can still expose sensitive material in an ordinary label. The sample has no screen recording, transcript storage or cloud service.

The client places readable text over the pixels. It preserves text and selected semantics such as links and headings. It does not reproduce every native accessibility action. Custom drawings, inaccessible apps, elevated windows, unusual window managers and some virtualized content can be incomplete. There is no OCR. Linux requires X11. Windows requires matching primary-screen coordinates. Each scan is bounded to 5,000 nodes and providers can omit content.

A future RFB proposal could use [SetEncodings](https://www.rfc-editor.org/rfc/rfc6143.html#section-7.5.2) for discovery and bind a separately authorized, encrypted text stream to the desktop session. Existing viewers can keep using plain RFB. See [verification and measurements](TESTING.md) for what this build actually does.
