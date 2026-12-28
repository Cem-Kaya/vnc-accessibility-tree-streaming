"""Expose the example window's visible AT-SPI controls as newline-delimited JSON."""
import json
import socket
import sys
import time

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi as A, GLib

S = A.StateType
ROLES = {A.Role.FRAME: "window", A.Role.FILLER: "group", A.Role.PANEL: "group",
         A.Role.LABEL: "label", A.Role.PUSH_BUTTON: "button", A.Role.CHECK_BOX: "checkbox"}


def rectangle(r):
    return [r.x, r.y, r.width, r.height]


def visible_lines(item, text):
    """AT-SPI offsets count Unicode characters. Boxes use screen pixels."""
    lines = []
    start = 0
    while start < len(text):
        line = A.Text.get_string_at_offset(item, start, A.TextGranularity.LINE)
        # GTK can return the preceding line at a wrap boundary.
        if line.end_offset == start:
            line = A.Text.get_string_at_offset(item, start + 1, A.TextGranularity.LINE)
        end = line.end_offset
        if line.start_offset != start or end <= start or line.content != text[start:end]:
            raise ValueError("Text changed during scan")
        rect = A.Text.get_range_extents(item, start, end, A.CoordType.SCREEN)
        lines.append([start, end, *rectangle(rect)])
        start = end
    return lines


def snapshot(desktop, pid):
    apps = (desktop.get_child_at_index(i) for i in range(desktop.get_child_count()))
    app = next((a for a in apps if a and a.get_process_id() == pid), None)
    if not app or app.get_child_count() != 1:
        raise ValueError("Expected one sample window")
    nodes, paths, focus = [], {}, None

    def visit(item, parent):
        nonlocal focus
        if len(nodes) >= 64 or item.get_process_id() != pid:
            raise ValueError("Unexpected application")
        state, role = item.get_state_set(), item.get_role()
        if role == A.Role.PASSWORD_TEXT or not state.contains(S.SHOWING) or not state.contains(S.VISIBLE):
            return
        box = rectangle(A.Component.get_extents(item, A.CoordType.SCREEN))
        index = len(nodes)
        paths[item.path] = index
        node = dict(id=index, parent=parent, role=ROLES[role], box=box)
        nodes.append(node)
        if state.contains(S.FOCUSED):
            focus = index
        if node["role"] in ("window", "group"):
            for i in range(item.get_child_count()):
                visit(item.get_child_at_index(i), index)
        else:
            node["text"] = item.get_name()
            if role == A.Role.LABEL:
                node["lines"] = visible_lines(item, node["text"])
            if role == A.Role.CHECK_BOX:
                node["checked"] = state.contains(S.CHECKED)

    visit(app.get_child_at_index(0), None)
    if not nodes or nodes[0]["box"] != [0, 0, 1120, 640]:
        raise ValueError("Sample does not fill the screen")
    return nodes, paths, focus


class Stream:
    def __init__(self, pid):
        self.pid, self.desktop = pid, A.get_desktop(0)
        self.clients, self.paths, self.nodes = set(), {}, []
        self.rev = self.last_scan = 0
        self.pending, self.focus = False, None
        self.listener = A.EventListener.new(self.changed, None)
        for event in ("object:state-changed:focused", "object:state-changed:checked",
                      "object:property-change:accessible-name", "object:bounds-changed",
                      "object:text-changed", "object:children-changed", "window:destroy"):
            self.listener.register(event)
        GLib.timeout_add(1200, self.request)

    def accept(self, server, _condition):
        peer, _ = server.accept()
        peer.setblocking(False)
        self.clients.add(peer)
        self.nodes, self.paths = [], {}  # The new reader needs a full tree.
        self.request()
        return True

    def send(self, kind, **data):
        frame = json.dumps(dict(type=kind, rev=self.rev, **data), separators=(",", ":"))
        for peer in self.clients.copy():
            try:
                peer.sendall((frame + "\n").encode())
            except OSError:
                self.clients.remove(peer)
                peer.close()

    def changed(self, event, *_):
        if not self.clients:
            return
        self.request()
        # Only focus needs an immediate message. Avoid querying a defunct window.
        if "focused" in event.type and event.detail1 and event.source.get_process_id() == self.pid:
            key = self.paths.get(event.source.path)
            if key is not None:
                self.focus = key
                self.send("focus", focus=key)

    def request(self):
        if self.clients and not self.pending:
            self.pending = True
            GLib.timeout_add(12, self.scan)
        return True

    def scan(self):
        self.pending = False
        try:
            nodes, paths, focus = snapshot(self.desktop, self.pid)
        except (GLib.Error, ValueError, AttributeError, KeyError, TypeError, RuntimeError):
            self.nodes, self.paths = [], {}
            self.send("clear")
            return False
        # GTK animations often cause many scans of the same text.
        now = time.monotonic()
        if nodes == self.nodes and paths == self.paths and focus == self.focus and now - self.last_scan < 1:
            return False
        self.rev += 1
        self.focus = focus
        if self.nodes and paths == self.paths and all(
                (a["role"], a["parent"]) == (b["role"], b["parent"]) for a, b in zip(self.nodes, nodes)):
            changes = [n for n in nodes if n != self.nodes[n["id"]]]
            self.send("patch", changes=changes, focus=focus)
        else:
            self.send("tree", nodes=nodes, focus=focus)
        self.nodes, self.paths, self.last_scan = nodes, paths, now
        return False


if __name__ == "__main__":
    A.init()
    A.set_timeout(200, 500)
    stream = Stream(int(sys.argv[1]))
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(sys.argv[2])
        server.listen()
        GLib.io_add_watch(server, GLib.PRIORITY_DEFAULT, GLib.IO_IN, stream.accept)
        GLib.MainLoop().run()
