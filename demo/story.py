"""The only program visible on the isolated sample display."""
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk

page = 0
stories = [
    "At sunrise the ferry pulled away from the pier. A ginger cat watched the gulls from a blue bench.",
    "Halfway across the bay, the wind picked up. The cat curled up in a coil of warm rope.",
    "At the far pier, a bell rang twice. The cat stepped ashore and waited for the next boat.",
]
w = Gtk.Window(title="The ferry")
w.set_decorated(False)
w.set_default_size(1120, 640)
w.connect("destroy", Gtk.main_quit)
style = Gtk.CssProvider()
style.load_from_data(b"""
* {font: 26px Sans; color: #152d38;}
window {background: #faf7ee;}
#title {font: bold 58px Serif;}
#kicker {font: bold 22px Sans; color: #11635c;}
#page {font: 22px Sans;}
#story {font: 34px Sans;}
button {background: #145b54; color: #fff; border: 0; border-radius: 9px;
        font: bold 25px Sans; padding: 12px 24px;}
button label {color: #fff; font: bold 25px Sans; text-shadow: none;}
button:hover {background: #0a4943;}
check {min-width: 25px; min-height: 25px; margin-right: 12px;}
button:focus, checkbutton:focus {outline: 4px solid #ab4000; outline-offset: 4px;}
""")
Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
col.set_border_width(55)
w.add(col)


def label(text, css_id):
    item = Gtk.Label(label=text, xalign=0)
    item.set_name(css_id)
    col.pack_start(item, False, False, 0)
    return item


label("A SHORT STORY", "kicker")
label("The ferry", "title")
counter = label("", "page")
story = label("", "story")
story.set_line_wrap(True)
story.set_max_width_chars(47)
mark = Gtk.CheckButton(label="Mark as read")
mark.set_halign(Gtk.Align.START)
col.pack_start(mark, False, False, 0)
row = Gtk.Box(spacing=16)
col.pack_end(row, False, False, 0)


def show(number):
    global page
    page = number % len(stories)
    story.set_text(stories[page])
    counter.set_text(f"Passage {page+1} of {len(stories)}")


back = Gtk.Button(label="Previous passage")
back.connect("clicked", lambda *_: show(page-1))
forward = Gtk.Button(label="Next passage")
forward.connect("clicked", lambda *_: show(page+1))
row.pack_start(back, False, False, 0)
row.pack_end(forward, False, False, 0)
show(0)
w.show_all()
w.move(0, 0)
w.present()
mark.grab_focus()
Gtk.main()
