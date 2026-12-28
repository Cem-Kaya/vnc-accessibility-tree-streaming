"""Read visible controls on the current X11 display via AT-SPI, as JSON lines."""
import json
import sys
import time

import gi
gi.require_version("Atspi", "2.0")
from gi.repository import Atspi as A, GLib
from screen import RECT, Screen, box, same_display, visible_parts

S, XY = A.StateType, A.CoordType.SCREEN
ERRORS = (GLib.Error, ValueError, RuntimeError, AttributeError, TypeError, OverflowError)
CLOCK = time.monotonic


def send(kind, **fields):
    print(json.dumps(dict(type=kind, **fields), ensure_ascii=False, separators=(",", ":")), flush=True)


def key(item):
    return f"{item.get_process_id()}:{item.path}"


def text_lines(item, region, origin):
    """Ask for just the visible rows, including in editors scrolled far down."""
    x, y, w, h = box(region.get_extents())
    xy = A.CoordType.WINDOW if origin else XY
    ox, oy = origin or (0, 0)
    count = A.Text.get_character_count(item)
    offset = max(0, A.Text.get_offset_at_point(item, x+1-ox, y+1-oy, xy)) if count > 300 else 0
    text, lines = "", []
    for _ in range(160):
        if offset >= count or len(text) >= 32768:
            break
        row = A.Text.get_string_at_offset(item, offset, A.TextGranularity.LINE)
        if row and row.end_offset == offset:  # GTK wrap boundary
            row = A.Text.get_string_at_offset(item, offset+1, A.TextGranularity.LINE)
        if not row or row.end_offset <= offset or row.start_offset < 0:
            break
        offset = row.end_offset
        a = row.start_offset
        b = a + len((row.content or "").rstrip("\r\n"))
        if b <= a:
            continue
        rect = box(A.Text.get_range_extents(item, a, b, xy))
        rect[0] += ox
        rect[1] += oy
        if rect[1] >= y+h:
            break
        if rect[2] <= 0 or rect[3] <= 0:
            continue
        for left, top, width, height in visible_parts(region, rect):
            if height < rect[3]/2:
                continue
            start, end = a, b
            middle = top+height//2
            if left > rect[0]:
                start = max(a, A.Text.get_offset_at_point(item, left-ox, middle-oy, xy))
            if left+width < rect[0]+rect[2]:
                end = min(b, A.Text.get_offset_at_point(item, left+width-1-ox, middle-oy, xy)+1)
            part = row.content[start-a:end-a] if a <= start < end <= b else ""
            if part.strip():
                lines.append([len(text),len(text)+len(part),left,top,width,height])
                text += part+"\n"
    return text.rstrip("\n"), lines


def describe(item, state, role, bounds, window, clip, origin):
    visible = clip.copy()
    visible.intersect(RECT(*bounds))
    if visible.is_empty():
        return {}
    result = {"bounds":bounds, "window":window.key}
    if "Text" in item.get_interfaces():
        try:
            text, lines = text_lines(item, visible, origin)
            if lines:
                result.update(text=text, lines=lines)
        except ERRORS:
            pass
    name = (item.get_name() or "").strip()
    if name and name != result.get("text"):
        result["name"] = name[:2048]
    if not result.get("text") and "Value" in item.get_interfaces():
        result["value"] = str(A.Value.get_current_value(item))
    if state.contains(S.CHECKABLE) or role in ("check box", "radio button"):
        result["checked"] = state.contains(S.CHECKED)
    if not state.contains(S.ENABLED):
        result["disabled"] = True
    if state.contains(S.EXPANDABLE):
        result["expanded"] = state.contains(S.EXPANDED)
    if state.contains(S.SELECTED):
        result["selected"] = True
    return result


class Reader:
    def __init__(self):
        self.screen, self.bus = Screen(), A.get_desktop(0)
        self.pending = self.walking = self.dirty = False
        self.known, self.focus = set(), None
        self.events = A.EventListener.new(self.changed, None)
        for name in ("state-changed:focused", "state-changed:checked", "state-changed:showing",
                     "state-changed:expanded", "state-changed:selected", "text-changed",
                     "property-change:accessible-name", "property-change:accessible-value",
                     "visible-data-changed", "children-changed", "bounds-changed"):
            self.events.register("object:"+name)
        for name in ("activate", "deactivate", "destroy", "create", "move", "resize"):
            self.events.register("window:"+name)
        GLib.io_add_watch(self.screen.x.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN, self.moved)
        GLib.timeout_add(600, self.request)
        self.request()

    def moved(self, *_):
        while self.screen.x.pending_events():
            self.screen.x.next_event()
        return self.request()

    def changed(self, event, *_):
        try:
            if "focused" in event.type and event.detail1:
                ident = key(event.source)
                if ident in self.known:
                    self.focus = ident
                    send("focus", id=ident)
            self.request()
        except ERRORS:
            self.request()

    def request(self):
        if self.walking:
            self.dirty = True
        elif not self.pending:
            self.pending = True
            GLib.timeout_add(16, self.start)
        return True

    def start(self):
        self.pending, self.walking = False, True
        self.scan = self.walk()
        GLib.idle_add(self.step)
        return False

    def step(self):
        until = CLOCK()+.004
        try:
            while CLOCK() < until:
                next(self.scan)
            return True
        except StopIteration:
            pass
        except (OSError, *ERRORS):
            self.known.clear()
            send("clear")
        self.walking = False
        if self.dirty:
            self.dirty = False
            self.request()
        return False

    def walk(self):
        started = CLOCK()
        width, height, windows = self.screen.layers()
        layout = [w.describe() for w in windows]
        apps, nodes, seen, owners = {}, [], set(), {}
        limited, focus, size = False, None, 0
        for i in range(self.bus.get_child_count()):
            try:
                app = self.bus.get_child_at_index(i)
                pid = app.get_process_id()
                if same_display(pid):
                    apps[pid] = app
            except ERRORS:
                continue
        for pid in dict.fromkeys(w.pid for w in windows if w.pid in apps):
            targets = [w for w in windows if w.pid == pid]
            # GTK 4 often returns (0,0) for every SCREEN position on X11.
            try:
                app = apps[pid]
                relative = app.get_toolkit_name() == "GTK" and app.get_toolkit_version().startswith("4.")
            except ERRORS:
                relative = False
            xy = A.CoordType.WINDOW if relative else XY
            stack = [(apps[pid], None, None, 0, False, None)]
            deadline = CLOCK()+.55
            while stack:
                yield
                if len(seen) >= 5000 or size > 2000000 or CLOCK() > min(deadline, started+2):
                    limited = True
                    break
                item, parent, frame, depth, menu, clip = stack.pop()
                try:
                    if isinstance(item, tuple):
                        item = item[0].get_child_at_index(item[1])
                    owner = item.get_process_id()
                    if owner not in owners:
                        owners[owner] = same_display(owner)
                    ident = key(item)
                    if not owners[owner] or ident in seen or depth > 64:
                        continue
                    seen.add(ident)
                    state = item.get_state_set()
                    if state.contains(S.DEFUNCT) or item.get_role() == A.Role.PASSWORD_TEXT:
                        continue
                    role = item.get_role_name() or "control"
                    if depth and not state.contains(S.SHOWING):
                        continue
                    menu = menu or "menu" in role or role in ("tool tip","list box")
                    if depth:
                        bounds = box(A.Component.get_extents(item, xy)) if "Component" in item.get_interfaces() else []
                        if depth == 1 and bounds:
                            if relative:
                                matches = [w for w in targets if w.client[2:] == bounds[2:]]
                                if len(matches) != 1:
                                    continue
                                frame = matches[0]
                            else:
                                frame = min(targets, key=lambda w:w.distance(bounds))
                                if frame.distance(bounds) > 160:
                                    continue
                            clip = frame.region
                        if frame is None:
                            continue
                        origin = frame.client[:2] if relative else None
                        if origin and bounds:
                            bounds[0] += origin[0]
                            bounds[1] += origin[1]
                        target = frame
                        if menu and bounds:
                            target = next((w for w in targets if w.popup and w.covers(bounds)), frame)
                        if target is not frame:
                            clip = target.region
                        elif role in ("document web","document frame","scroll pane","viewport") and bounds and min(bounds[2:])>0:
                            clip = clip.copy()
                            clip.intersect(RECT(*bounds))
                        node = dict(id=ident, parent=parent, role=role)
                        if bounds and min(bounds[2:]) > 0 and max(map(abs,bounds)) < 100000:
                            node.update(describe(item, state, role, bounds, target, clip, origin))
                        if state.contains(S.FOCUSED) and "bounds" in node:
                            focus = ident
                        size += sum(len(v) for v in node.values() if isinstance(v,str))
                        nodes.append(node)
                        parent = ident
                    count = min(item.get_child_count(), 5000-len(seen))
                    for i in reversed(range(count)):
                        stack.append(((item,i), parent, frame, depth+1, menu, clip))
                except GLib.Error:
                    if CLOCK() > deadline or CLOCK()-started > 1.2:
                        limited = True
                        break
                except ERRORS:
                    continue
        # Discard a snapshot built across a window move or a lock.
        w, h, fresh = self.screen.layers()
        if (w,h,[win.describe() for win in fresh]) != (width,height,layout):
            self.dirty = True
            return
        self.known = {n["id"] for n in nodes if "bounds" in n}
        self.focus = focus
        send("tree", width=width, height=height, windows=layout, focus=focus, nodes=nodes, limited=limited)


if __name__ == "__main__":
    A.init()
    A.set_timeout(120, 300)
    reader = Reader()
    GLib.MainLoop().run()
