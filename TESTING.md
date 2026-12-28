# Verification

For the quickest manual check, follow [Test the difference](README.md#test-the-difference). The automated checks below use real VNC and a separate virtual display. They check what Chrome exposes and which input reaches the remote app. Listen with your own assistive technology to check speech.

## Troubleshooting

- **The browser cannot connect.** Keep the launcher running and reopen the full link from the terminal. A refresh can lose the tokens. On another computer, use the current launcher's tunnel command and keep the printed `127.0.0.1` address. The terminal can stay silent while the tunnel is working.
- **The launcher cannot find a module or noVNC.** Use `/usr/bin/python3` so the system packages are visible. Check `/usr/share/novnc/app/ui.js`. The [two-line hook](PROTOCOL.md#the-novnc-hook) expects the noVNC 1.6 connect listener. We tested with noVNC 1.6, TigerVNC 1.15 and websockify 0.13 on Ubuntu 26.04.
- **The picture works but Find gets no matches.** Check that you used **With accessibility**. Try the sample first. In a real X11 session, turn on desktop accessibility support and reopen the apps. On Windows, check the [console reader and SSH user](windows/README.md). The Windows helper must be able to reach the same primary display as the VNC server.
- **“Waiting for remote text”** means the viewer is waiting for a fresh tree. **“Some app text is unavailable”** means the provider returned a partial scan. Try a simple text editor to check whether this is specific to one application.
- **“Waiting for matching screen size”** means the browser hid an overlay that would be misaligned. Allow a resize to settle. Check that the VNC server and the reader capture the same display.
- **Find works but Magnifier stays silent.** Verify that Magnifier reads an ordinary local web page. Check the reading modifier setting and use left Alt for the prototype's Ctrl + Alt gesture. Other Magnifier shortcuts may go to the remote application.

## Repeatable checks

Install the [sample dependencies](README.md#1-install-and-launch), Google Chrome and `python3-venv`. Run these commands from the checkout. The browser test starts and stops its own sample.

```sh
/usr/bin/python3 -m venv .venv
.venv/bin/python -m pip install playwright==1.57.0
/usr/bin/python3 -B tests/relay.py
env -u DISPLAY .venv/bin/python -B tests/browser.py
```

The relay test checks large snapshots, late subscribers, skipped patches and clearing. The browser test checks both printed links, the tunnel port, Chrome Find and 185 word and control points at five viewer sizes against GTK's geometry. It also checks the local accessibility tree, a reading click without remote activation, Ctrl release after zooming, independent socket delays, stale data recovery and ordinary VNC without the text channel.

For a desktop smoke test, open an editor, a terminal and a calculator. Open and close a menu, move one app over another, minimize it and restore it. Read a control in an unfocused app, then click normally. Repeat with another viewer joining while a window is changing. On Windows, check a browser menu as well as a page.

## Real application results

In one development session the Linux viewer exposed text from Mousepad, a VTE terminal, Galculator, and GTK 4 and Qt 6 test windows together. A menu appeared and disappeared with the application. A reading gesture on the calculator sent no remote input and a normal click entered one digit.

In a Windows 11 VM, Edge opened the English Wikipedia [Screen reader article](https://en.wikipedia.org/wiki/Screen_reader). A second browser opened the same article directly. We matched the article layout to a 1,257 × 668 CSS-pixel viewport, accounting for Edge's toolbar and scrollbar.

- All 53 fully visible reference links with text labels were present in the stream within seven horizontal and six vertical pixels. This check covers the visible reference set only.
- The local browser's pointer and text-caret hit tests matched 100 sampled word centers in the title and opening paragraph. All 22 items in the Edge menu had a matching pointer target. Closing the menu removed them.
- Across seven Page Down and Home pairs, the median time from the VNC key event to a changed picture sample was about 95 ms. Readable article text changed after 310 ms at the median, ranging from 161 to 409 ms. The earlier desktop implementation took 1,735 ms at the median for readable text. Measurements capture the first change, before any speech, on the host running the VM.
- The first Windows desktop snapshot with Edge maximized had 749 nodes and 116,352 bytes of JSON. The 39 tree and patch messages in the test covered about 20 seconds and totaled 2.62 MB before transport overhead. One idle update took 239 bytes. The median Windows collection time was 123 ms. Changes in page layout, device speed, load and network latency will affect these figures.

The reference page and desktop can change. These observations cover one document and exclude speech latency. To check actual speech, use Windows Magnifier with Ctrl+Alt+left-click over a word that wraps onto a second line, a link, then a menu item. Verify that reading a link leaves the page in place.
