"""A new or slow subscriber must never receive a patch without a base."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from collector import Hub, Viewer, encode


def frame(value):
    return {"type":"tree", "width":800, "height":600, "windows":[], "focus":None,
            "nodes":[{"id":str(i), "parent":None, "role":"text",
                      "name":value if i == 0 else "x"*1600} for i in range(200)]}


hub = Hub([])
hub.update(frame("first"))
assert len(encode(hub.tree)) > 300000
viewer = Viewer(hub, None)
hub.viewers.add(viewer)
hub.update(frame("second"))
assert viewer.pending.pop("tree")["type"] == "tree"
hub.update(frame("third"))
assert viewer.pending["tree"]["type"] == "patch"
hub.update(frame("fourth"))
assert viewer.pending.pop("tree") == hub.tree
hub.update({"type":"locked"})
assert list(viewer.pending) == ["clear"] and hub.tree is None
hub.update(frame("fifth"))
assert viewer.pending["tree"]["type"] == "tree"
print("Large frames, joining mid-stream, skipped patches and clearing passed")
