"""X11 owns stacking and clipping. AT-SPI alone cannot see opaque windows."""
import os
from pathlib import Path

import cairo
from Xlib import X, display, error

RECT = cairo.RectangleInt


def box(r):
    return [r.x, r.y, r.width, r.height]


def same_display(pid):
    # Separate X sessions of one user can share the same AT-SPI bus.
    try:
        fields = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
        return [v[8:].split(b".")[0] for v in fields if v.startswith(b"DISPLAY=")] == [
            os.environ["DISPLAY"].split(".")[0].encode()]
    except OSError:
        return False


def visible_parts(region, bounds):
    cut = region.copy()
    cut.intersect(RECT(*bounds))
    return [box(cut.get_rectangle(i)) for i in range(cut.num_rectangles())]


class Screen:
    def __init__(self):
        self.x = display.Display()
        self.root = self.x.screen().root
        self.pid = self.x.intern_atom("_NET_WM_PID")
        self.saver = self.x.has_extension("MIT-SCREEN-SAVER")
        self.root.change_attributes(event_mask=X.SubstructureNotifyMask | X.StructureNotifyMask)
        self.x.flush()

    def owner(self, frame, rect):
        # Reparenting window managers wrap each client in a decoration window.
        for w in [frame, *frame.query_tree().children]:
            info = w.get_full_property(self.pid, X.AnyPropertyType)
            if info is not None and len(info.value):
                client = box(rect)
                if w != frame:
                    inner = w.get_geometry()
                    client = [rect.x+inner.x, rect.y+inner.y, inner.width, inner.height]
                return int(info.value[0]), client
        return None, box(rect)

    def layers(self):
        if self.saver and self.root.screensaver_query_info().state == 1:
            raise PermissionError("Screen locked")
        root = self.root.get_geometry()
        free = cairo.Region(RECT(0, 0, root.width, root.height))
        windows = []
        for w in reversed(self.root.query_tree().children):
            try:
                attr = w.get_attributes()
                if attr.map_state != X.IsViewable or attr.win_class != X.InputOutput:
                    continue
                rect = RECT(*box(w.get_geometry()))
                visible = free.copy()
                visible.intersect(rect)
                if visible.is_empty():
                    continue
                free.subtract(rect)
                pid, client = self.owner(w, rect)
                if pid:
                    try:
                        name = Path(f"/proc/{pid}/comm").read_text().strip().lower()
                        if name in ("i3lock", "slock", "xlock", "xscreensaver", "light-locker") or "screensav" in name:
                            raise PermissionError("Locker visible")
                    except FileNotFoundError:
                        pid = None
                windows.append(Window(str(w.id), pid, box(rect), visible, attr.override_redirect, client))
            except (error.BadWindow, error.BadDrawable):
                continue
        return root.width, root.height, windows


class Window:
    def __init__(self, key, pid, bounds, region, popup, client):
        self.key, self.pid, self.bounds = key, pid, bounds
        self.region, self.popup, self.client = region, popup, client

    def distance(self, bounds):
        return sum(abs(a-b) for a,b in zip(self.bounds, bounds))

    def covers(self, bounds):
        x, y, w, h = self.bounds
        a, b, c, d = bounds
        return x <= a+c/2 < x+w and y <= b+d/2 < y+h

    def describe(self):
        return dict(id=self.key, bounds=self.bounds)
