# Verification

## Repeatable checks

Install the private sample dependencies from the README, Google Chrome and `python3-venv`. Run these commands from the checkout.

```sh
/usr/bin/python3 -m venv .venv
.venv/bin/python -m pip install playwright==1.57.0
/usr/bin/python3 -B tests/relay.py
env -u DISPLAY .venv/bin/python -B tests/browser.py
```

The relay test checks large snapshots, late subscribers, skipped patches and clearing. The browser test uses a separate display and real VNC. It checks 185 word and control points at five viewer sizes against GTK's geometry. It also checks the local accessibility tree, a reading click without remote activation, Ctrl release after zooming, independent socket delays, stale data recovery and ordinary VNC without the extension.

For a desktop smoke test, open an editor, a terminal and a calculator. Open and close a menu, move one app over another, minimize it and restore it. Read a control in an unfocused app, then click normally. Repeat with another viewer joining while a window is changing. On Windows, check a browser menu as well as a page.

## Real application results

In one development session the Linux viewer exposed text from Mousepad, a VTE terminal, Galculator, and GTK 4 and Qt 6 test windows together. A menu appeared and disappeared with the application. A reading gesture on the calculator sent no remote input and a normal click entered one digit.

In a Windows 11 VM, Edge opened the English Wikipedia [Screen reader article](https://en.wikipedia.org/wiki/Screen_reader). A second browser opened the same article directly. We matched the article layout to a 1,257 × 668 CSS-pixel viewport, accounting for Edge's toolbar and scrollbar.

- All 53 fully visible reference links with text labels were present in the stream within seven horizontal and six vertical pixels. This check covers the visible reference set only.
- The local browser's pointer and text-caret hit tests matched 100 sampled word centers in the title and opening paragraph. All 22 items in the Edge menu had a matching pointer target. Closing the menu removed them.
- Across seven Page Down and Home pairs, the median time from the VNC key event to a changed picture sample was about 95 ms. Readable article text changed after 310 ms at the median, ranging from 161 to 409 ms. The earlier desktop implementation took 1,735 ms at the median for readable text. Measurements capture the first change, before any speech, on the host running the VM.
- The first Windows desktop snapshot with Edge maximized had 749 nodes and 116,352 bytes of JSON. The 39 tree and patch messages in the test covered about 20 seconds and totaled 2.62 MB before transport overhead. One idle update took 239 bytes. The median Windows collection time was 123 ms. Changes in page layout, device speed, load and network latency will affect these figures.

The reference page and desktop can change. These observations cover one document and exclude speech latency. To check actual speech, use Windows Magnifier with Ctrl+Alt+left-click over a word that wraps onto a second line, a link, then a menu item. Verify that reading a link leaves the page in place.
