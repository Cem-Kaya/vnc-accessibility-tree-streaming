# VNC Accessibility Tree Streaming

Many visually impaired people, including people who are legally blind, rely on **accessibility metadata** to use a computer. Apps share this information so a screen reader can announce whether a checkbox is checked and Windows Magnifier can read the words under the pointer.

**Standard VNC sends the screen image without that metadata.** A button labeled “Next passage” reaches your computer as pixels. Your screen reader has no button label to announce.

This prototype streams the remote app’s accessibility tree alongside the picture and lines up the text in your browser. With Windows Magnifier, hold **Ctrl + left Alt** and left-click **Next passage** to hear its label without turning the page. Click normally when you’re ready to move on.

**AI agents** can use the same tree to work faster and avoid mistakes. In the sample, an agent can find **Mark as read** by name and click it only if the checkbox is unchecked.

[Try the sample](#try-the-sample) · [Test the difference](#test-the-difference) · [Share a desktop](#share-a-desktop) · [Protocol](PROTOCOL.md) · [Tests and measurements](TESTING.md)

## Try the sample

Start on **Linux**. The sample opens a short story called *The ferry* on its own virtual display. Your real desktop stays private. You can run it from a terminal, over SSH, or from a Wayland session. You need no Windows VM or existing VNC server.

### 1. Install and launch

These commands use the system Python and packages tested on Ubuntu 26.04. The launcher expects noVNC in `/usr/share/novnc`.

```sh
sudo apt update
sudo apt install git novnc python3-websockify tigervnc-standalone-server \
  python3-xlib python3-cairo python3-gi gir1.2-atspi-2.0 gir1.2-gtk-3.0 \
  at-spi2-core dbus-daemon xauth x11-utils fonts-dejavu-core
git clone https://github.com/Cem-Kaya/vnc-accessibility-tree-streaming.git
cd vnc-accessibility-tree-streaming
/usr/bin/python3 demo/run.py
```

Next time, run just `/usr/bin/python3 demo/run.py` from the repository folder. Leave that terminal open.

### 2. Open the viewer

The launcher prints **With accessibility** and **VNC only**. Both links control the same session. Keep them private. Start with **With accessibility**.

- **On the same Linux computer**, open the full link in Chrome.
- **On a Windows PC or another computer**, first make sure you can SSH into the Linux host. In a terminal on the viewing computer, paste the `ssh` command the launcher printed. Replace `user@linux-host` with your SSH login. Leave it running, then open the full viewer link in Chrome on that computer. Keep `127.0.0.1` and the port exactly as printed.

The link contains temporary access tokens. The viewer clears them from the address bar after connecting. To reconnect, reopen the original terminal link. Each launch generates new links and a new tunnel command.

## Test the difference

**With Windows Magnifier**

1. Press **Windows key + Plus** to turn on Magnifier. Use its [default reading keys](https://support.microsoft.com/en-us/accessibility/windows/magnifier/how-to-use-magnifier-reading).
2. Hold **Ctrl + left Alt** and left-click **Next passage**. Listen for the label. The counter should stay on **Passage 1 of 3**. Use left Alt because right Alt can act as AltGr.
3. Release the keys and click **Next passage** normally. The counter should change once to **Passage 2 of 3**. Try reading a word on the second line of the new paragraph.

**In Chrome, with or without a screen reader**

Open both links in separate tabs. Use Chrome’s menu to open **Find** and search for `Next passage`. Chrome should find the label in **With accessibility** and return zero matches in **VNC only**. Both tabs show the same picture. Use the browser menu because the remote desktop can receive keyboard shortcuts.

**Stop** with **Ctrl+C** in the launcher terminal and in the SSH terminal if you used one. Closing a tab leaves the launcher running.

## Share a desktop

- **Linux X11** — After the sample setup, run `sudo apt install tigervnc-scraping-server`. Open a terminal inside the X11 desktop you want to share and run `/usr/bin/python3 demo/run.py --desktop`. View it from a different computer to avoid showing the viewer inside itself. Try reading a sentence in a text editor while Calculator has focus. Full desktop capture requires X11.
- **Windows** — Follow the [Windows desktop guide](windows/README.md) to share a signed-in Windows session. If you only want to use Magnifier to view Linux, the sample steps above are enough.

Sharing a real desktop grants control and can expose private text. Keep the viewer on loopback, use SSH for remote access, and stop sharing before leaving your computer. Apps with incomplete accessibility support may omit text.

## How it works

1. TigerVNC or a Windows VNC server supplies the picture. [noVNC](https://github.com/novnc/noVNC) displays it and sends normal input through [websockify](https://github.com/novnc/websockify).
2. [Linux AT-SPI](linux.py) or [Windows UI Automation](windows/reader.cpp) supplies visible text, roles, focus and screen positions. A [relay](collector.py) sends updates over a separate WebSocket. The picture and text can arrive independently.
3. The [browser overlay](overlay.js) aligns real text with the image. [Input handling](input.js) keeps the reading gesture local and passes ordinary clicks to the remote app. Speech comes from your local assistive technology.

**AccessibilityTree** is the proposed name for an optional VNC capability. This working prototype uses a temporary copy of noVNC and leaves your installed programs unchanged. It has no assigned RFB encoding. See the [protocol and two-line integration](PROTOCOL.md) for details.

If the picture appears without readable text, see [troubleshooting](TESTING.md#troubleshooting).
