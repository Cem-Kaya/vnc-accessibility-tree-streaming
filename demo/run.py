"""Run the system's TigerVNC, noVNC and websockify on a private test desktop."""
from contextlib import ExitStack, suppress
import os
from pathlib import Path
import random
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time

from websockify.auth_plugins import ExpectOrigin
from websockify.token_plugins import ReadOnlyTokenFile
from websockify.websocketproxy import WebSocketProxy

HERE = Path(__file__).resolve().parent
NOVNC = Path("/usr/share/novnc")


def prepare_viewer(web):
    """Only the temporary copy is changed. Leave the installed viewer alone."""
    web.mkdir()
    for folder in ("app", "core", "vendor"):
        shutil.copytree(NOVNC/folder, web/folder)
    for name in ("vnc.html", "package.json"):
        shutil.copy(NOVNC/name, web)
    (web/"defaults.json").write_text('{"autoconnect":true}')
    (web/"mandatory.json").write_text('{"resize":"scale","host":"","view_clip":false}')
    for name in ("tree.js", "overlay.js", "input.js", "overlay.css"):
        shutil.copy(HERE.parent/name, web)

    ui = web/"app/ui.js"
    source = ui.read_text()
    anchor = 'UI.rfb.addEventListener("connect", UI.connectFinished);'
    if source.count(anchor) != 1:
        raise RuntimeError("Unexpected noVNC client. See the two-line hook in README.md.")
    hook = 'UI.rfb.addEventListener("connect", () => attach(UI.rfb));'
    ui.write_text("import { attach } from '../overlay.js';\n" + source.replace(anchor, anchor + "\n        " + hook))


def stop(child):
    with suppress(ProcessLookupError):
        os.killpg(child.pid, signal.SIGTERM)
    try:
        child.wait(3)
    except subprocess.TimeoutExpired:
        os.killpg(child.pid, signal.SIGKILL)
        child.wait()


def launch(tmp, stack):
    # A separate X cookie, D-Bus and home keep the collector off the user's desktop.
    number = next(i for i in random.sample(range(160, 800), 100)
                  if not Path(f"/tmp/.X11-unix/X{i}").exists() and not Path(f"/tmp/.X{i}-lock").exists())
    display = f":{number}"
    auth = tmp/"Xauthority"
    auth.touch(mode=0o600)
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), DISPLAY=display, XAUTHORITY=str(auth),
               XDG_RUNTIME_DIR=str(tmp), DBUS_SESSION_BUS_ADDRESS=f"unix:path={tmp}/bus",
               LANG="C.UTF-8", GTK_MODULES="gail:atk-bridge", GDK_BACKEND="x11",
               NO_AT_BRIDGE="0", GSETTINGS_BACKEND="memory")

    def start(*args, **kwargs):
        child = subprocess.Popen(args, env=env, start_new_session=True, **kwargs)
        stack.callback(stop, child)
        return child

    subprocess.run(["xauth", "-q"], input=f"add {display} . {secrets.token_hex(16)}\n",
                   env=env, text=True, check=True)
    rfb, tree = tmp/"rfb.sock", tmp/"tree.sock"
    server = start("Xvnc", display, "-auth", auth, "-geometry", "1120x640", "-depth", "24",
                   "-nolisten", "tcp", "-rfbport", "-1", "-UseIPv4=0", "-UseIPv6=0",
                   "-rfbunixpath", rfb, "-rfbunixmode", "0600", "-SecurityTypes", "None",
                   "-AcceptSetDesktopSize=0", "-SendCutText=0", "-AcceptCutText=0",
                   "-AlwaysShared", "-desktop", "VNC Accessibility Tree Streaming")
    for _ in range(100):
        if server.poll() is not None:
            raise RuntimeError("TigerVNC could not start")
        if rfb.is_socket() and subprocess.run(["xdpyinfo"], env=env, capture_output=True).returncode == 0:
            break
        time.sleep(.05)
    else:
        raise RuntimeError("TigerVNC did not become ready")

    bus = start("dbus-daemon", "--session", "--nofork", "--address="+env["DBUS_SESSION_BUS_ADDRESS"],
                "--print-address=1", stdout=subprocess.PIPE)
    if not bus.stdout.readline():
        raise RuntimeError("Private D-Bus session failed")
    bus.stdout.close()
    story = start(sys.executable, "-B", HERE/"story.py")
    reader = start(sys.executable, "-B", HERE.parent/"collector.py", str(story.pid), tree)
    for _ in range(100):
        if reader.poll() is not None or story.poll() is not None:
            raise RuntimeError("The example or accessibility provider exited")
        if tree.is_socket():
            return rfb, tree
        time.sleep(.05)
    raise RuntimeError("Accessibility provider did not become ready")


def main():
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    os.umask(0o077)
    cache = Path.home()/".cache"
    cache.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="vnc-at-", dir=cache) as folder, ExitStack() as stack:
        tmp = Path(folder)
        prepare_viewer(tmp/"web")
        rfb, tree = launch(tmp, stack)
        # Stock websockify maps two random tokens to two independent Unix sockets.
        video_key, tree_key = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
        routes = tmp/"routes"
        routes.write_text(f"{video_key}: unix_socket:{rfb}\n{tree_key}: unix_socket:{tree}\n")
        listener = stack.enter_context(socket.socket())
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        proxy = WebSocketProxy(listen_fd=listener.fileno(), web=str(tmp/"web"), file_only=True,
                               token_plugin=ReadOnlyTokenFile(str(routes)), auth_plugin=ExpectOrigin(origin))
        print("Private demo link. Stop with Ctrl+C.", flush=True)
        print(f"{origin}/vnc.html#path=websockify%3Ftoken%3D{video_key}&tree={tree_key}", flush=True)
        proxy.start_server()


if __name__ == "__main__":
    main()
