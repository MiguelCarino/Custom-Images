#!/usr/bin/python3 -I
"""Screenshot walk of the kiosk menu (tests/kiosk/run.sh), in the language LANG says.

    gui.py OUTDIR

Starts the real carino-menu (as a module, so it can be driven), then shows Start, every Settings
page (with advanced settings open), the quick panel, a branded message, question and error dialog,
Glance (carino-menu --glance) and the setup notice, saving a screenshot of each. Fails when the menu raises or a page doesn't appear.
"""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import time
import traceback

OUT = sys.argv[1]
os.makedirs(OUT, exist_ok=True)
loader = importlib.machinery.SourceFileLoader("carino_menu", "/usr/bin/carino-menu")
spec = importlib.util.spec_from_loader("carino_menu", loader)
m = importlib.util.module_from_spec(spec)
loader.exec_module(m)
m.install_translation()
from gi.repository import GLib, Gtk  # noqa: E402

PAGES = ["about", "network", "time", "sound", "display", "language", "keyboard", "licence", "updates", "logs"]
errors = []
orig_hook = sys.excepthook
sys.excepthook = lambda *e: (errors.append("".join(traceback.format_exception(*e))), orig_hook(*e))


def shot(name):
    subprocess.run(f"xwd -root -silent | magick xwd:- {OUT}/{name}.png", shell=True, check=False)


def steps(app):
    w = app.win
    yield "01-start", lambda: None
    for i, p in enumerate(PAGES):
        def show(p=p):
            w.open_settings(p)
            page = w.settings_stack.get_visible_child()
            sw = getattr(page.get_child().get_child() if hasattr(page.get_child(), "get_child") else page, "adv_switch", None)
            if sw:
                sw.set_active(True)
        yield f"{i + 2:02d}-{p}", show

    # Carino Home: Start in tile mode, with the image's tiles
    def tiles_mode():
        m.TILES_FILES = ("/src/files/purposes/home/usr/share/carino-home/tiles.conf",)
        m.VOICE_KEY = "/src/files/purposes/home/usr/libexec/carino-voice-key"   # voice is in Home: Speak shows
        w.cfg.update(START="tiles", KIND="Living room")
        w.show_start()

    def meeting_mode():
        w.cfg.update(START="", KIND="Meeting room")
        w.start_box.get_style_context().remove_class("tilesmode")
        w.gear.hide()
        m.clear(w.tile_grid)
        w.tile_grid.hide()
    yield "85-home-tiles", tiles_mode

    # An app open on screen: Start lists it under "Open now" (an xterm stands in, as the meeting app isn't here)
    def open_app():
        app.other = subprocess.Popen(["xterm", "-title", "Meeting notes", "-geometry", "60x10+40+40"])
    yield "86-app-opened", lambda: (meeting_mode(), open_app())
    yield "87-start-open-apps", w.show_start

    # Licensed, in Carino mode, with a RustDesk ID: Start's status column and the Support page
    def licensed():
        os.makedirs(m.STATE, exist_ok=True)
        for name, text in (("licence", "key=CARI-7K2M-4XRP-H8VT-Q9XD\ntype=online\norg=Grupo Convento\n"
                                       "site=Meeting rooms\nstate=active\nexpires=2027-11-23\n"
                                       "message=Licensed\n"),
                           ("mode", "mode=carino\nmonitoring=on\n"), ("rustdesk-id", "123456789\n")):
            with open(os.path.join(m.STATE, name), "w") as f:
                f.write(text)
        # What the Carino Support program keeps (root-only), as after activating and a check-in
        on = {"remote": True, "vpn": True, "monitoring": True, "backup": False}
        state = {"key": "CARI-7K2M-4XRP-H8VT-Q9XD", "token": "tok", "device": "d1", "kind": "appliance",
                 "type": "online", "mode": "carino", "org": "Grupo Convento", "site": "Meeting rooms",
                 "expires": "2027-11-23", "state": "active", "message": "Licensed",
                 "checked": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                 "policy": {"support": "active", "offered": on, "agreed": on, "remote": True, "vpn": True,
                            "vpn_kind": "headscale", "monitoring": True, "backup": {"on": False}},
                 "consent": dict(on, at="2026-11-26T00:00:00Z", text_version="2026-11-24")}
        with open(os.path.join(m.STATE, "state.json"), "w") as f:
            json.dump(state, f)
        w.show_start()
    yield "88-start-licensed", licensed
    yield "89-licence-active", lambda: w.open_settings("licence")

    # The quick panel: what the Windows key opens during a call
    yield "90-quick", lambda: (w.show_quick(), w.show_all())

    def dialog(kind):
        # Its own program: see tests/kiosk/dialog.py
        app.dialog = subprocess.Popen([sys.executable, "-I", os.path.join(os.path.dirname(__file__), "dialog.py"),
                                       kind, "4.5"])

    w_hidden = [False]

    def hide_menu():
        if not w_hidden[0]:
            w.hide()
            w_hidden[0] = True
    for kind in ("confirm", "agree", "error", "power"):
        yield f"9{'caep'.index(kind[0]) + 1}-dialog-{kind}", lambda k=kind: (hide_menu(), dialog(k))
    yield "95-notice", lambda: (hide_menu(),
                                setattr(app, "notice", subprocess.Popen(
                                    ["/usr/libexec/carino-notice", "Setting up this device",
                                     "Downloading its apps. This needs an internet connection and can take "
                                     "several minutes."])))

    yield "96-glance", lambda: (hide_menu(), getattr(app, "notice", None) and app.notice.terminate(),
                                setattr(app, "glance", subprocess.Popen(["/usr/bin/carino-menu", "--glance"])))


def drive(app):
    it = steps(app)
    pending = [None]

    def tick():
        if pending[0]:
            shot(pending[0])
        try:
            name, act = next(it)
        except StopIteration:
            for p in ("notice", "glance", "other"):
                if getattr(app, p, None):
                    getattr(app, p).terminate()
            app.quit()
            return False
        try:
            act()
        except Exception:
            errors.append(traceback.format_exc())
        pending[0] = name
        return True
    GLib.timeout_add(2600, tick)


class TestApp(m.App):
    # A subclass: PyGObject binds do_activate when the class is made, so patching m.App does nothing.
    def do_activate(self):
        super().do_activate()
        drive(self)


GLib.timeout_add_seconds(240, lambda: (errors.append("timed out"), app.quit()))   # never hang a test run
app = TestApp()
app.run(None)
missing = [p for p in ["01-start"] + [f"{i + 2:02d}-{p}" for i, p in enumerate(PAGES)]
           if not os.path.exists(f"{OUT}/{p}.png")]
if errors or missing:
    print("\n".join(errors), f"missing screenshots: {missing}" if missing else "", file=sys.stderr)
    sys.exit(1)
print(f"ok: {len(os.listdir(OUT))} screenshots in {OUT} ({os.environ.get('LANG')})")
