#!/usr/bin/python3 -I
"""Show one of the menu's branded dialogs alone, for a screenshot (tests/kiosk/gui.py).

    dialog.py confirm|agree|error|power SECONDS

Under the test's Xvfb a second window of a GTK program paints black, so each dialog is the only
window of its own program here; on the kiosk they open over the menu as usual.
"""
import importlib.machinery
import importlib.util
import sys

loader = importlib.machinery.SourceFileLoader("carino_menu", "/usr/bin/carino-menu")
spec = importlib.util.spec_from_loader("carino_menu", loader)
m = importlib.util.module_from_spec(spec)
loader.exec_module(m)
m.install_translation()
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

kind, seconds = sys.argv[1], float(sys.argv[2])
prov = Gtk.CssProvider()
prov.load_from_data(m.CSS)
Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
texts = {"confirm": ("Shut down now?", None, [("Cancel", 0), ("Shut down", 1)]),
         "agree": ("Let Carino Systems connect to this device?",
                   "Carino will be able to connect to help at any time, without someone accepting at the screen: "
                   "through RustDesk with a password made for this device that only Carino receives, and over SSH "
                   "on Carino's private support network. You can turn it off here at any time.",
                   [("Cancel", 0), ("I agree", 1)]),
         "error": ("It didn't work.", None, [("OK", 1)]),
         "power": ("Turn this device off?", None,
                   [("Cancel", 0), ("Log out", 4), ("Suspend", 3), ("Restart", 2), ("Shut down", 1)])}
title, secondary, buttons = texts[kind]
d = Gtk.MessageDialog(modal=False, buttons=Gtk.ButtonsType.NONE, text=title,
                      message_type=Gtk.MessageType.ERROR if kind == "error" else Gtk.MessageType.QUESTION)
if secondary:
    d.format_secondary_text(secondary)
for text, resp in buttons:
    d.add_button(text, resp)
m.Menu.brand(None, d, 1, error=kind == "error")
d.set_position(Gtk.WindowPosition.CENTER)
GLib.timeout_add(int(seconds * 1000), Gtk.main_quit)
Gtk.main()
