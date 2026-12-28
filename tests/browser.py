"""Run the actual demo and compare Chrome with the isolated GTK display."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
SYSTEM_PYTHON = "/usr/bin/python3"


@contextmanager
def demo():
    cache = Path.home()/".cache"
    cache.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache) as home:
        child = subprocess.Popen([SYSTEM_PYTHON, "-B", HERE.parent/"demo/run.py"],
                                 env={**os.environ, "HOME":home}, stdout=subprocess.PIPE, text=True)
        try:
            assert "Private" in child.stdout.readline()
            assert child.stdout.readline().strip() == "With accessibility"
            url = child.stdout.readline().strip()
            assert child.stdout.readline().strip() == "VNC only"
            plain = child.stdout.readline().strip()
            assert plain.startswith("http://127.0.0.1:") and "&tree=" not in plain
            assert url.startswith(plain + "&tree=")
            port = urlsplit(url).port
            assert "user@linux-host" in child.stdout.readline()
            assert f"-L 127.0.0.1:{port}:127.0.0.1:{port} " in child.stdout.readline()
            tmp, = (Path(home)/".cache").glob("vnc-at-*")
            for file in ("vnc.html", "core/rfb.js"):
                assert (tmp/"web"/file).read_bytes() == (Path("/usr/share/novnc")/file).read_bytes()
            yield url, plain, tmp
        finally:
            child.send_signal(signal.SIGINT)
            assert child.wait(timeout=12) == 0
        assert not tmp.exists()


def verify(browser, url, plain, tmp):
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(error.name))
    page.set_default_timeout(7500)
    page.add_init_script(path=HERE/"probes.js")
    page.goto(url)
    tree = page.locator("#accessibility-tree")
    forward = tree.get_by_text("Next passage")
    expect(forward).to_be_visible()
    assert not page.evaluate("location.hash")
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), LANG="C.UTF-8",
               DBUS_SESSION_BUS_ADDRESS="unix:path="+str(tmp/"bus"))
    points = json.loads(subprocess.check_output([SYSTEM_PYTHON, "-B", HERE/"points.py"], env=env))
    # The bar slides through the same position while opening and closing.
    expect(page.locator("#noVNC_transition")).to_be_hidden()
    page.wait_for_function("""() => {
        const bar = document.querySelector('#noVNC_control_bar');
        return !bar.classList.contains('noVNC_open') && bar.getBoundingClientRect().right < 1;
    }""")
    sizes = [(1400,970), (900,750), (680,850), (1750,690), (1920,1080)]
    for w, h in sizes:
        page.set_viewport_size({"width":w, "height":h})
        page.wait_for_function("""() => {
            const canvas = document.querySelector('#noVNC_container canvas').getBoundingClientRect();
            const text = document.querySelector('#accessibility-tree').getBoundingClientRect();
            return Math.min(innerWidth - canvas.width, innerHeight - canvas.height) < 1 &&
                ['left','top','width','height'].every(k => Math.abs(canvas[k] - text[k]) < 0.5);
        }""")
        failures = page.evaluate("points => misses(points)", points)
        assert not failures, (w, h, failures)
    print(f"Passed {len(points)*len(sizes)} word and control hit tests")
    ax = page.context.new_cdp_session(page).send("Accessibility.getFullAXTree")
    names = {n.get("name", {}).get("value") for n in ax["nodes"] if not n["ignored"]}
    assert {"Next passage", "Previous passage", "Mark as read"} <= names
    assert any("ginger cat" in (name or "") for name in names)
    assert page.evaluate("window.find('Next passage')")
    page.evaluate("getSelection().removeAllRanges()")

    mark = tree.get_by_text("Mark as read")
    mark.click()
    expect(tree.locator("[data-role=checkbox]")).to_have_attribute("aria-description", "Checkbox, checked")
    page.keyboard.press("Tab")
    focus = tree.locator("[data-focused]")
    expect(focus).to_have_text("Previous passage")
    page.evaluate("gate.count=true")
    forward.click(modifiers=["Control", "Alt"])
    page.wait_for_timeout(250)
    expect(focus).to_have_text("Previous passage")
    expect(tree).to_contain_text("Passage 1 of 3")
    assert page.evaluate("gate.forwarded === 0")
    print("Reading an unfocused button sent no key or button press")

    # Zoom, keep Ctrl held, then use a local Magnifier click. Ctrl-up is
    # still owed to the guest even if the browser auto-repeats Ctrl.
    page.keyboard.down("Control")
    page.mouse.wheel(0, 90)
    page.wait_for_function("gate.keyBalance === 1")
    page.keyboard.down("Control")
    page.keyboard.down("Alt")
    page.mouse.click(*forward.evaluate("e=>{const r=e.getBoundingClientRect(); return [r.x+10,r.y+10]}"))
    page.keyboard.up("Alt")
    page.keyboard.up("Control")
    page.wait_for_function("gate.keyBalance === 0")
    expect(tree).to_contain_text("Passage 1 of 3")
    page.evaluate("gate.forwarded=0")
    print("Ctrl has a matching release after zoom and reading")

    page.evaluate("gate.before=gate.pixels(); gate.paused='rfb'")
    forward.click()
    expect(tree).to_contain_text("Passage 2 of 3")
    page.wait_for_function("gate.rfb.length > 0")
    assert page.evaluate("gate.pixels() === gate.before && gate.forwarded === 1")
    page.evaluate("gate.resume()")
    page.wait_for_function("gate.pixels() !== gate.before")
    page.evaluate("gate.before=gate.pixels(); gate.paused='access'")
    forward.click()
    page.wait_for_function("gate.pixels() !== gate.before")
    expect(tree.locator("p")).to_have_count(0)
    assert page.evaluate("gate.lost > 0")
    page.evaluate("gate.resume()")
    expect(tree).to_contain_text("Passage 3 of 3", timeout=7500)
    print("Independent delivery, stale text removal and recovery passed")
    # A gap in the revisions must discard all text and reconnect.
    page.evaluate("""() => {
        const data = new TextEncoder().encode('{"type":"patch","rev":9999,"changes":[],"focus":null}\\n');
        gate.sockets.access.dispatchEvent(new MessageEvent("message", {data:data.buffer}));
    }""")
    expect(tree.locator("p")).to_have_count(0)
    expect(tree).to_contain_text("Passage 3 of 3")
    page.evaluate("gate.sockets.rfb.close()")
    expect(tree).to_have_count(0)
    assert not errors, errors
    page.close()

    baseline = browser.new_page()
    paths = []
    baseline.on("websocket", lambda ws: paths.append(urlsplit(ws.url).path))
    baseline.goto(plain)
    baseline.wait_for_selector(".noVNC_connected #noVNC_container canvas", timeout=7500)
    expect(baseline.locator("#accessibility-tree")).to_have_count(0)
    assert not baseline.evaluate("location.hash || window.find('Next passage')")
    assert paths == ["/websockify"]
    baseline.close()
    print("Both printed links passed. Only the accessible viewer exposed the label to Find.")


if __name__ == "__main__":
    with demo() as (url, plain, tmp), sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True)
        try:
            verify(browser, url, plain, tmp)
        finally:
            browser.close()
