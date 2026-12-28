"""Independent expected positions from the demo display, never the viewer DOM."""
import json

import gi

gi.require_version('Atspi', '2.0')
from gi.repository import Atspi as A


def positions():
    result = []

    def visit(obj):
        role = obj.get_role()
        if role == A.Role.LABEL:
            text = A.Text.get_text(obj, 0, -1)
            end = 0
            for word in text.split():
                start = text.index(word, end)
                end = start + len(word)
                r = A.Text.get_range_extents(obj, start, end, A.CoordType.SCREEN)
                result.append([r.x + r.width/2, r.y + r.height/2, word, 'word'])
        elif role in (A.Role.CHECK_BOX, A.Role.PUSH_BUTTON):
            r = A.Component.get_extents(obj, A.CoordType.SCREEN)
            for portion in (.15, .5, .85):
                result.append([r.x + r.width*portion, r.y + r.height/2, obj.get_name(), 'button'])
        for i in range(obj.get_child_count()):
            visit(obj.get_child_at_index(i))

    root = A.get_desktop(0)
    for i in range(root.get_child_count()):
        app = root.get_child_at_index(i)
        if app.get_name() == "story.py":
            visit(app)
    assert len(result) >= 30
    return result


if __name__ == "__main__":
    A.init()
    print(json.dumps(positions()))
