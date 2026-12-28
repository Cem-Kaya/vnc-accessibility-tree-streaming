"""Run the system's TigerVNC, noVNC and websockify on an isolated sample or a full desktop."""
from contextlib import ExitStack, suppress
import argparse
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
        raise RuntimeError("Unexpected noVNC client. See the two-line hook in PROTOCOL.md.")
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


def sample(tmp, start):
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

    subprocess.run(["xauth", "-q"], input=f"add {display} . {secrets.token_hex(16)}\n",
                   env=env, text=True, check=True)
    rfb = tmp/"rfb.sock"
    server = start(env, "Xvnc", display, "-auth", auth, "-geometry", "1120x640", "-depth", "24",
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

    bus = start(env, "dbus-daemon", "--session", "--nofork", "--address="+env["DBUS_SESSION_BUS_ADDRESS"],
                "--print-address=1", stdout=subprocess.PIPE)
    if not bus.stdout.readline():
        raise RuntimeError("Private D-Bus session failed")
    bus.stdout.close()
    start(env, sys.executable, "-B", HERE/"story.py")
    return env, rfb


def windows_reader(host):
    """Use a separate SSH connection to the Windows user running reader.exe."""
    if host.startswith("-") or not host.strip() or any(c.isspace() for c in host):
        raise ValueError("Expected an SSH host alias or user@host")
    return ["ssh", "-nT", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes",
            "-oConnectTimeout=5", "-oServerAliveInterval=4", "-oServerAliveCountMax=2",
            "-oLogLevel=ERROR", host, r"AccessibilityTree\stream.exe"]


def launch(tmp, stack, desktop=False, windows=None, port=None):
    children = []

    def start(env, *args, **kwargs):
        child = subprocess.Popen(args, env=env, start_new_session=True, **kwargs)
        stack.callback(stop, child)
        children.append(child)
        return child

    if windows:
        env = os.environ.copy()
        provider = windows_reader(windows)
        rfb = tmp/"rfb.sock" if port is None else f"127.0.0.1:{port}"
    elif desktop:
        env, rfb = os.environ.copy(), tmp/"rfb.sock"
        if not env.get("DISPLAY") or env.get("XDG_SESSION_TYPE") == "wayland":
            raise RuntimeError("Desktop mode needs an active X11 display")
        start(env, "X0tigervnc", "-display", env["DISPLAY"], "-rfbport", "-1",
              "-UseIPv4=0", "-UseIPv6=0", "-rfbunixpath", rfb, "-rfbunixmode", "0600",
              "-SecurityTypes", "None", "-AlwaysShared", "-AcceptSetDesktopSize=0",
              "-SendCutText=0", "-AcceptCutText=0")
    else:
        env, rfb = sample(tmp, start)
    if not windows:
        provider = [sys.executable, "-B", HERE.parent/"linux.py"]
    tree = tmp/"tree.sock"
    start(env, sys.executable, "-B", HERE.parent/"collector.py", tree, *provider)
    for _ in range(120):
        if any(c.poll() is not None for c in children):
            raise RuntimeError("A desktop component exited")
        if (port is not None or rfb.is_socket()) and tree.is_socket():
            return rfb, tree
        time.sleep(.05)
    raise RuntimeError("The display or accessibility socket did not become ready")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--desktop", action="store_true", help="share the current X11 desktop and control it")
    mode.add_argument("--windows", metavar="SSH_HOST", help="read UI Automation over SSH")
    parser.add_argument("--rfb-port", type=int, help="local port of the Windows VNC tunnel")
    args = parser.parse_args()
    if (args.windows is not None) != (args.rfb_port is not None) or (
            args.rfb_port is not None and not 1 <= args.rfb_port <= 65535):
        parser.error("Pass both --windows SSH_HOST and --rfb-port PORT for a Windows desktop")
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    os.umask(0o077)
    cache = Path.home()/".cache"
    cache.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="vnc-at-", dir=cache) as folder, ExitStack() as stack:
        tmp = Path(folder)
        prepare_viewer(tmp/"web")
        rfb, tree = launch(tmp, stack, args.desktop, args.windows, args.rfb_port)
        # Stock websockify maps two random tokens to two independent Unix sockets.
        video_key, tree_key = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
        routes = tmp/"routes"
        video = rfb if args.windows else f"unix_socket:{rfb}"
        routes.write_text(f"{video_key}: {video}\n{tree_key}: unix_socket:{tree}\n")
        listener = stack.enter_context(socket.socket())
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        origin = f"http://127.0.0.1:{port}"
        proxy = WebSocketProxy(listen_fd=listener.fileno(), web=str(tmp/"web"), file_only=True,
                               token_plugin=ReadOnlyTokenFile(str(routes)), auth_plugin=ExpectOrigin(origin))
        viewer = f"{origin}/vnc.html#path=websockify%3Ftoken%3D{video_key}"
        print("Private links grant desktop control. Stop with Ctrl+C.")
        print("With accessibility")
        print(f"{viewer}&tree={tree_key}")
        print("VNC only")
        print(viewer)
        print("Viewing from another computer? Replace user@linux-host and run there")
        print(f"ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:{port}:127.0.0.1:{port} user@linux-host", flush=True)
        proxy.start_server()


if __name__ == "__main__":
    main()
