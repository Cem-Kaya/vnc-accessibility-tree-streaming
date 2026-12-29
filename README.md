# VNC Accessibility Tree Streaming

Many visually impaired people, including people who are legally blind, rely on **accessibility metadata** to use a computer. Screen readers use it to announce a button’s name or tell you whether a checkbox is checked. Windows Magnifier uses it to read the words under your pointer.

**Standard VNC sends the screen image without that metadata.** When I ask Windows Magnifier to read a Wikipedia paragraph over VNC, all I hear is “Image. Image.”

This prototype streams the remote app’s **accessibility tree** alongside the picture. It lines up the text in your browser so your local screen reader can read it. With Windows Magnifier, hold **Ctrl + left Alt** and left-click **the text you want to hear**. A normal click still controls the remote desktop.

[Watch the demo](#watch-the-demo) · [Try the sample](#try-the-sample) · [Test the difference](#test-the-difference) · [Share a desktop](#share-a-desktop) · [Protocol](PROTOCOL.md) · [Tests and measurements](TESTING.md)

## Watch the demo

<a href="https://youtu.be/bXhvT_DSS5Y" title="I Made VNC Work With My Screen Reader">
  <img src="docs/demo.webp" width="432" alt="Watch the Windows and Linux accessibility demo on YouTube">
</a>

[Watch on YouTube with English captions (2:35)](https://youtu.be/bXhvT_DSS5Y) · [Read a description of the demo](docs/demo.md)

<details>
<summary>Play the video here on GitHub (unmute to hear Magnifier)</summary>

https://github.com/user-attachments/assets/02a88dea-aeaa-48d3-9e2b-1c66bc6aa226

</details>

Listen to Magnifier try the same paragraph [with standard VNC (0:36)](https://youtu.be/bXhvT_DSS5Y?t=36) and [with accessibility streaming (0:56)](https://youtu.be/bXhvT_DSS5Y?t=56). Then hear it [read a Linux text editor while Calculator has focus (1:25)](https://youtu.be/bXhvT_DSS5Y?t=85).

**How could this help AI agents?** A screenshot alone gives an agent no access to the app’s accessibility metadata. With access to the tree, an agent could find a setting by name and see that it’s already on, saving time and avoiding a click that would turn it off.

## Try the sample

The video shows real Windows and Linux desktops. You can try the same reading gesture with *The ferry*, a short story that runs on a separate **Linux** display. Your real desktop stays private. You can run the sample from a terminal, over SSH, or from a Wayland session. You need no Windows VM or existing VNC server.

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
2. Hold **Ctrl + left Alt** and left-click the words **ginger cat** in the first paragraph. Listen for Magnifier to read from that point. Use left Alt because right Alt can act as AltGr.
3. Try the same gesture on the button that advances the story, at the bottom right. You should hear its label and stay on **Passage 1 of 3**. Release the keys and click the button normally to advance to **Passage 2 of 3**.

**In Chrome, with or without a screen reader**

Open both links in separate tabs. Use Chrome’s menu to open **Find** and search for `The ferry`. Chrome should find the story title in **With accessibility** and return zero matches in **VNC only**. Both tabs show the same picture. Use the browser menu because the remote desktop can receive keyboard shortcuts.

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
