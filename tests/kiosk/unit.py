#!/usr/bin/python3 -I
"""Unit tests for the kiosk's programs, run inside the test container (tests/kiosk/run.sh).

The tree's files are already copied over the image there, so the programs are tested where they
live (/usr/bin, /usr/libexec, /usr/share). Commands that need the outside world (pactl, nmcli,
xrandr, feh) are replaced by small fakes on PATH.
"""
import ast
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET

MENU = "/usr/bin/carino-menu"
I18N = "/usr/share/carino-kiosk/i18n"
SUPPORT = "/usr/bin/carino-support"
WALLPAPER = "/usr/libexec/carino-wallpaper"
STATE = "/var/lib/carino-support"
KIOSK_RD = "/var/home/kiosk/.var/app/com.rustdesk.RustDesk/config/rustdesk"


def load_menu():
    loader = importlib.machinery.SourceFileLoader("carino_menu", MENU)
    spec = importlib.util.spec_from_loader("carino_menu", loader)
    m = importlib.util.module_from_spec(spec)
    loader.exec_module(m)
    return m


def sh(*cmd, env=None, input=None):
    r = subprocess.run(cmd, capture_output=True, text=True, env=env, input=input, timeout=120)
    return r.returncode, r.stdout + r.stderr


def fake_bin(d, name, body):
    p = os.path.join(d, name)
    with open(p, "w") as f:
        f.write("#!/bin/bash\n" + body + "\n")
    os.chmod(p, os.stat(p).st_mode | stat.S_IEXEC)


M = load_menu()


class Translation(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(I18N, "es.json"), encoding="utf-8") as f:
            self.es = json.load(f)
        self.saved = (M.CATALOG, M.PATTERNS)
        M.CATALOG = self.es
        M.PATTERNS = [(re.compile("^" + re.escape(k).replace(r"\{\}", "(.+?)") + "$", re.S), v)
                      for k, v in self.es.items() if "{}" in k]

    def tearDown(self):
        M.CATALOG, M.PATTERNS = self.saved

    def test_catalog_is_complete_text(self):
        for k, v in self.es.items():
            self.assertTrue(v.strip(), f"empty translation for {k!r}")
            self.assertEqual(k.count("{}"), v.count("{}"), f"placeholders differ: {k!r}")

    def test_exact_and_templates(self):
        cases = {
            "Shut down": "Apagar",
            "Log out now?": "¿Cerrar sesión ahora?",
            "Connected to Office · automatic address": "Conectado a Office · dirección automática",
            "Licensed to Acme": "Con licencia de Acme",
            "Wi-Fi Office (80%) · no internet": "Wi-Fi Office (80%) · sin internet",
            "94.0 GB, 89.6 GB free": "94.0 GB, 89.6 GB libres",
            "Remote support:   No remote support": "Soporte remoto:   Sin soporte remoto",
        }
        for en, es in cases.items():
            self.assertEqual(M._(en), es)

    def test_unknown_text_stays(self):
        for t in ("Office-WiFi", "192.168.0.11/24", "America/Mexico_City", ""):
            self.assertEqual(M._(t), t)

    def test_multiline(self):
        self.assertEqual(M._("Shut down\nRestart"), "Apagar\nReiniciar")

    def test_every_static_string_in_spanish(self):
        """Literal text the menu shows (in its widget helpers) has a Spanish entry."""
        with open(MENU, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        helpers = {"label", "button", "icon_button", "Page", "message", "agree", "confirm", "add_buttons", "append",
                   "set_text", "CheckButton", "dialog-title"}
        shown = set()
        for n in ast.walk(tree):
            if not isinstance(n, ast.Call):
                continue
            name = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
            if name not in helpers:
                continue
            for a in n.args + [k.value for k in n.keywords if k.arg in ("label", "text", "title", "button_text")]:
                # One literal (Python joins adjacent literals), shown as is: text starting with a capital.
                if isinstance(a, ast.Constant) and isinstance(a.value, str) and a.value[:1].isupper() and " " in a.value:
                    shown.add(a.value)
        missing = sorted(t for t in shown if M._(t) == t and t not in self.es)
        self.assertEqual(missing, [], "add these to es.json")


class SoundOutputs(unittest.TestCase):
    CARDS = [{"name": "alsa_card.pci-0000_00_1f.3", "active_profile": "output:analog-stereo+input:analog-stereo",
              "properties": {"device.description": "Built-in Audio"},
              "profiles": {
                  "off": {"description": "Off", "sinks": 0, "sources": 0, "priority": 0, "available": True},
                  "output:analog-stereo+input:analog-stereo": {"description": "Analog Stereo Duplex", "sinks": 1,
                                                               "sources": 1, "priority": 6565, "available": True},
                  "output:hdmi-stereo": {"description": "Digital Stereo (HDMI) Output", "sinks": 1, "sources": 0,
                                         "priority": 5900, "available": True},
                  "output:hdmi-stereo+input:analog-stereo": {
                      "description": "Digital Stereo (HDMI) Output + Analog Stereo Input", "sinks": 1, "sources": 1,
                      "priority": 5965, "available": True},
                  "output:hdmi-stereo-extra1": {"description": "Digital Stereo (HDMI 2) Output", "sinks": 1,
                                                "sources": 0, "priority": 5700, "available": False}}}]

    def setUp(self):
        self.run = M.run

    def tearDown(self):
        M.run = self.run

    def test_hdmi_keeps_microphone_and_unplugged_marked(self):
        M.run = lambda *c, **k: (True, json.dumps(self.CARDS))
        out = M.hidden_outputs()
        ids = [o[0] for o in out]
        self.assertIn("profile:alsa_card.pci-0000_00_1f.3:output:hdmi-stereo+input:analog-stereo", ids)
        self.assertNotIn("profile:alsa_card.pci-0000_00_1f.3:output:hdmi-stereo", ids)
        self.assertTrue(any("(nothing detected)" in o[1] for o in out))

    def test_dummy_output_is_no_device(self):
        sinks = [{"name": "auto_null", "description": "Dummy Output", "volume": {}}]

        def fake(*c, **k):
            if "sinks" in c:
                return True, json.dumps(sinks)
            if "cards" in c:
                return True, "[]"
            return True, "auto_null"
        M.run = fake
        devs, _default = M.audio_devices("sink")
        self.assertEqual(devs, [])

    def test_null_descriptions_get_names(self):
        # After a log out or restart PipeWire can describe the card before it is ready: "(null)".
        sinks = [{"name": "alsa_output.pci-0000_00_1f.3.hdmi-stereo", "description": "(null)", "volume": {}},
                 {"name": "alsa_output.pci-0000_00_1f.3.analog-stereo", "description": "(null) (null)",
                  "volume": {}, "properties": {"alsa.card_name": "HDA Intel PCH"}}]
        cards = [dict(self.CARDS[0], properties={"device.description": "(null)"})]

        def fake(*c, **k):
            if "sinks" in c:
                return True, json.dumps(sinks)
            if "cards" in c:
                return True, json.dumps(cards)
            return True, ""
        M.run = fake
        devs, _default = M.audio_devices("sink")
        descs = [d[1] for d in devs]
        self.assertEqual(descs[:2], ["HDMI (TV or screen)", "HDA Intel PCH"])
        self.assertFalse([d for d in descs if "(null)" in d], descs)
        self.assertTrue(any("(null)" in x for x in M.sound_descriptions()["sink"]))


class NetworkStatus(unittest.TestCase):
    def setUp(self):
        self.run = M.run

    def tearDown(self):
        M.run = self.run

    def fake(self, devices, connectivity, wifi=""):
        def run(*c, **k):
            if "device" in c and "TYPE,STATE,CONNECTION" in c:
                return True, devices
            if "CONNECTIVITY" in c:
                return True, connectivity
            if "wifi" in c:
                return True, wifi
            return False, ""
        M.run = run

    def test_cable_online(self):
        self.fake("ethernet:connected:Wired connection 1\nloopback:connected (externally):lo", "full")
        self.assertEqual(M.network_status(), ("network-wired-symbolic", "Cable · internet", True))

    def test_wifi_portal(self):
        self.fake("wifi:connected:Hotel", "portal", "yes:62\nno:40")
        icon, text, online = M.network_status()
        self.assertIn("Wi-Fi Hotel (62%)", text)
        self.assertIn("sign-in page", text)
        self.assertFalse(online)

    def test_nothing(self):
        self.fake("ethernet:unavailable:--", "none")
        self.assertEqual(M.network_status()[1], "No network")


class Hardware(unittest.TestCase):
    def test_menu_hardware(self):
        keys = [k for k, _v in M.hardware()]
        for k in ("Processor", "Memory", "Storage free", "Running for"):
            self.assertIn(k, keys)


class LicenceKey(unittest.TestCase):
    def test_capitals_and_dashes(self):
        self.assertEqual(M.format_key("cari"), "CARI")
        self.assertEqual(M.format_key("carix"), "CARI-X")
        self.assertEqual(M.format_key(" cari abcd-efgh_ijkl mnpq extra"), "CARI-ABCD-EFGH-IJKL-MNPQ")
        self.assertEqual(M.format_key("CARI-"), "CARI")
        self.assertEqual(M.format_key(""), "")


class Support(unittest.TestCase):
    """carino-support (the Carino Support program, Go) as root, on this container's throwaway state, against a
    stand-in licence service that answers as Carino's does: for a client on Headscale, on WireGuard, or with the
    VPN off. systemctl, tailscale, wg-quick and chage are stand-ins that record what they are asked (no systemd
    in the container)."""
    B32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
    WG = {"address": "10.215.3.7/32", "server_public_key": "S" * 43 + "=", "endpoint": "vpn.carino.systems:51820",
          "allowed_ips": "10.214.0.0/15", "keepalive": 25}

    @classmethod
    def key(cls, prefix="CARI"):
        import hashlib
        body = prefix + "ABCDEFGHJKMNPQR"
        return body + cls.B32[hashlib.sha256(body.encode()).digest()[0] % 32]

    def setUp(self):
        import http.server
        import threading
        shutil.rmtree(STATE, ignore_errors=True)
        os.makedirs(STATE, mode=0o755)
        self.tmp = tempfile.mkdtemp()
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        log = os.path.join(self.tmp, "calls")
        fake_bin(self.bin, "systemctl", f'echo "systemctl $*" >> {log}')
        fake_bin(self.bin, "tailscale", f'echo "tailscale $*" >> {log}\ncase "$1" in '
                 'up) mkdir -p /var/lib/tailscale; echo x > /var/lib/tailscale/tailscaled.state ;; '
                 'logout) rm -f /var/lib/tailscale/tailscaled.state ;; '
                 'status) if [ -e /var/lib/tailscale/tailscaled.state ]; then echo \'{"BackendState":"Running"}\'; '
                 'else echo \'{"BackendState":"NeedsLogin"}\'; fi ;; esac')
        fake_bin(self.bin, "wg-quick", f'echo "wg-quick $*" >> {log}')
        fake_bin(self.bin, "chage", f'echo "chage $*" >> {log}')
        self.seen = []
        self.answer = {"kind": "headscale", "vpn": True, "remote": True, "monitoring": True}
        test = self

        class Licence(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if self.path == "/api/speedtest":   # monitoring's daily speed test: not part of these tests
                    self.send_response(404)
                    self.end_headers()
                    return
                body = json.loads(raw or b"{}")
                test.seen.append((self.path, body))
                a = test.answer
                policy = {"support": "active", "vpn": a["vpn"], "vpn_kind": a["kind"], "remote": a["remote"],
                          "monitoring": a["monitoring"], "backup": {"on": False}}
                out = {"org": "Grupo Convento", "site": "Rooms", "expires": "2027-11-23", "state": "active",
                       "message": "Licensed", "policy": policy}
                if self.path == "/api/activate":
                    out.update(token="tok-123", device="d1")
                    if a["vpn"] and a["kind"] == "wireguard" and body.get("wg_public_key"):
                        out["wireguard"] = test.WG
                elif self.path == "/api/vpn":
                    out = {"wireguard": test.WG} if a["kind"] == "wireguard" else {"authkey": "hskey-2"}
                data = json.dumps(out).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(data)

        self.srv = http.server.HTTPServer(("127.0.0.1", 0), Licence)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{self.srv.server_port}"
        self.env = dict(os.environ, PATH=self.bin + ":" + os.environ["PATH"], CARINO_LICENCE_URL=url)
        os.makedirs(KIOSK_RD, exist_ok=True)
        with open(os.path.join(KIOSK_RD, "RustDesk.toml"), "w") as f:
            f.write("id = '987654321'\nsalt = 'x'\n\n[keys_confirmed]\n")
        shutil.chown(KIOSK_RD, "kiosk", "kiosk")
        shutil.chown("/var/home/kiosk", "kiosk", "kiosk")   # as on a device: its home is its own

    def tearDown(self):
        self.run_("remove", "--yes")   # while the stand-in still answers its release
        self.srv.shutdown()
        self.srv.server_close()
        for f in ("/etc/wireguard/carino.conf", "/var/lib/tailscale/tailscaled.state"):
            try:
                os.remove(f)
            except OSError:
                pass
        shutil.rmtree(STATE, ignore_errors=True)
        os.makedirs(STATE, mode=0o755)
        shutil.rmtree(self.tmp)

    def run_(self, *args):
        return sh(SUPPORT, *args, env=self.env)

    def calls(self):
        try:
            with open(os.path.join(self.tmp, "calls")) as f:
                return f.read()
        except OSError:
            return ""

    def state(self):
        with open(os.path.join(STATE, "state.json")) as f:
            return json.load(f)

    def kv(self, name):
        with open(os.path.join(STATE, name)) as f:
            return dict(ln.split("=", 1) for ln in f.read().splitlines() if "=" in ln)

    def activate(self, agree="remote,vpn,monitoring"):
        code, out = self.run_("activate", self.key(), "--agree", agree)
        self.assertEqual(code, 0, out)
        return out

    def wg_conf(self):
        with open("/etc/wireguard/carino.conf") as f:
            return f.read()

    def test_bad_key_refused_offline(self):
        code, out = self.run_("activate", "CARI-AAAA-BBBB-CCCC-DDDD", "--yes")
        self.assertNotEqual(code, 0)
        self.assertIn("not valid", out)
        self.assertEqual(self.seen, [])

    def test_remote_needs_licence(self):
        code, out = self.run_("remote", "carino", "--yes")
        self.assertNotEqual(code, 0)
        self.assertIn("needs a licence", out)

    def test_agreement_needed(self):
        self.activate()
        code, out = self.run_("remote", "public")   # no --yes, no terminal
        self.assertNotEqual(code, 0)
        self.assertIn("agreement", out)

    def test_menu_files(self):
        """The files the kiosk's menu and session read (readable by everyone, no secrets)."""
        self.assertEqual(self.run_("remote", "none")[0], 0)
        self.assertEqual(self.kv("mode"), {"mode": "none"})   # the kiosk session keeps RustDesk closed
        self.activate()
        lic, mode = self.kv("licence"), self.kv("mode")
        self.assertEqual(lic["key"], "CARI-ABCD-EFGH-JKMN-PQR" + self.key()[-1])
        self.assertEqual((lic["type"], lic["org"], lic["site"]), ("online", "Grupo Convento", "Rooms"))
        self.assertEqual(mode, {"mode": "carino", "monitoring": "on"})
        for f in ("licence", "mode"):
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(STATE, f)).st_mode), 0o644)
            self.assertNotIn("tok-123", open(os.path.join(STATE, f)).read())
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(STATE, "state.json")).st_mode), 0o600)
        code, out = self.run_("monitoring", "off")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.kv("mode")["monitoring"], "off")
        self.assertFalse(self.seen[-1][1]["consent"]["monitoring"])   # Carino is told

    def test_checkin_print(self):
        self.activate()
        code, out = self.run_("checkin", "--print")
        self.assertEqual(code, 0, out)
        d = json.loads(out)
        for k in ("host", "os", "cpu", "ram_gb", "storage", "interfaces"):
            self.assertIn(k, d)
        self.assertGreater(d["cpu"]["threads"], 0)
        self.assertGreater(d["ram_gb"], 0)
        self.assertEqual(d["remote_mode"], "carino")

    def test_rustdesk_password_lifecycle(self):
        self.activate()
        pw = self.state()["rustdesk_password"]
        self.assertRegex(pw, r"^[A-Za-z0-9]{16}$")
        toml = open(os.path.join(KIOSK_RD, "RustDesk.toml")).read()
        self.assertTrue(toml.startswith(f"password = '{pw}'\n"), toml)
        self.assertIn("id = '987654321'", toml)
        self.assertEqual(os.stat(os.path.join(KIOSK_RD, "RustDesk.toml")).st_uid, pwd_uid("kiosk"))
        self.assertIn("custom-rendezvous-server = 'rus.carino.systems'",
                      open(os.path.join(KIOSK_RD, "RustDesk2.toml")).read())
        skel = "/etc/skel/.var/app/com.rustdesk.RustDesk/config/rustdesk"
        self.assertIn("rus.carino.systems", open(os.path.join(skel, "RustDesk2.toml")).read())
        self.assertFalse(os.path.exists(os.path.join(skel, "RustDesk.toml")))   # the password: never for new accounts
        self.assertIn("chage -E -1 carino-support", self.calls())             # SSH with Carino's certificates
        # The same password on another check-in; masked in --print
        self.run_("checkin")
        self.assertEqual(self.state()["rustdesk_password"], pw)
        d = json.loads(self.run_("checkin", "--print")[1])
        self.assertEqual(d.get("rustdesk_password"), "(set)")
        self.assertEqual(d.get("rustdesk_id"), "987654321")
        # Public servers: Carino's server, password and SSH go, at once (Carino told after)
        code, out = self.run_("remote", "public", "--yes")
        self.assertEqual(code, 0, out)
        self.assertNotIn("rustdesk_password", self.state())
        self.assertNotIn("password", open(os.path.join(KIOSK_RD, "RustDesk.toml")).read())
        self.assertNotIn("rus.carino.systems", open(os.path.join(KIOSK_RD, "RustDesk2.toml")).read())
        self.assertIn("chage -E 0 carino-support", self.calls())
        self.assertEqual(self.kv("mode")["mode"], "public")
        self.assertNotIn("rustdesk_password", json.loads(self.run_("checkin", "--print")[1]))
        # Their own server
        code, out = self.run_("remote", "custom", "rd.example.com", "A" * 43 + "=", "--yes")
        self.assertEqual(code, 0, out)
        rd2 = open(os.path.join(KIOSK_RD, "RustDesk2.toml")).read()
        self.assertIn("custom-rendezvous-server = 'rd.example.com'", rd2)
        self.assertEqual(self.kv("mode")["rustdesk_host"], "rd.example.com")
        self.assertNotEqual(self.run_("remote", "custom", "bad host", "x", "--yes")[0], 0)

    def test_rustdesk_id_encrypted(self):
        # RustDesk 1.2+ keeps the ID encrypted (enc_id): the program asks RustDesk (--get-id), as the kiosk
        # account, and keeps the answer (rustdesk-id, which the menu reads too) for when RustDesk can't be asked.
        self.activate()
        with open(os.path.join(KIOSK_RD, "RustDesk.toml"), "w") as f:
            f.write("enc_id = '00abcdef'\nsalt = 'x'\n")
        fake = "/usr/local/bin/flatpak"
        with open(fake, "w") as f:
            f.write('#!/bin/sh\n[ "$(id -un)" = kiosk ] || exit 1\n'
                    'case "$*" in *--get-id*) echo "[INFO] starting"; echo 123456789 ;; esac\n')
        os.chmod(fake, 0o755)
        try:
            self.assertEqual(json.loads(self.run_("checkin", "--print")[1]).get("rustdesk_id"), "123456789")
        finally:
            os.remove(fake)
        self.assertEqual(open(os.path.join(STATE, "rustdesk-id")).read().strip(), "123456789")
        self.assertEqual(json.loads(self.run_("checkin", "--print")[1]).get("rustdesk_id"), "123456789")  # kept

    def test_isolated_licence(self):
        code, out = self.run_("activate", self.key("CISO"))
        self.assertEqual(code, 0, out)
        self.assertIn("Isolated Supported Organization", out)
        self.assertEqual(self.seen, [])                                       # nothing sent anywhere
        self.assertEqual(self.kv("licence")["type"], "isolated")
        self.assertNotEqual(self.run_("remote", "carino", "--yes")[0], 0)    # Carino needs an online licence
        self.assertEqual(self.run_("remote", "public", "--yes")[0], 0)
        self.assertIn("Isolated", self.run_("status")[1])
        self.assertEqual(self.run_("remove", "--yes")[0], 0)
        self.assertFalse(os.path.exists(os.path.join(STATE, "licence")))
        self.assertEqual(self.kv("mode"), {"mode": "none"})

    def test_nolicence(self):
        code, out = self.run_("nolicence", "--yes")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.kv("licence")["choice"], "none")
        self.assertIn("by choice", self.run_("status")[1])
        self.activate()                                                       # a licence later
        self.assertNotIn("choice", self.kv("licence"))

    def test_logs_arguments(self):
        self.assertNotEqual(self.run_("logs", "everything")[0], 0)
        self.assertNotEqual(self.run_("logs", "problems", "99999")[0], 0)
        self.assertNotEqual(self.run_("logs", "problems", "-5")[0], 0)

    def test_old_script_state_carries_over(self):
        """An appliance set up by the earlier carino-support script keeps its licence and choices."""
        with open(os.path.join(STATE, "device-token"), "w") as f:
            f.write("tok-123\n")
        with open(os.path.join(STATE, "licence"), "w") as f:
            f.write(f"key=CARI-OLD1-OLD2-OLD3-OLD4\ntype=online\norg=Grupo Convento\nsite=Rooms\nstate=active\n")
        with open(os.path.join(STATE, "mode"), "w") as f:
            f.write("mode=carino\nmonitoring=off\n")
        with open(os.path.join(STATE, "rustdesk-password"), "w") as f:
            f.write("Abcdefgh12345678")
        code, out = self.run_("checkin")
        self.assertEqual(code, 0, out)
        st = self.state()
        self.assertEqual((st["token"], st["key"], st["mode"], st["kind"]),
                         ("tok-123", "CARI-OLD1-OLD2-OLD3-OLD4", "carino", "appliance"))
        self.assertEqual(st["rustdesk_password"], "Abcdefgh12345678")
        self.assertFalse(st["consent"]["monitoring"])
        self.assertEqual(self.seen[0][0], "/api/checkin")

    def test_headscale_client(self):
        self.activate()
        self.assertIn("tailscale up --login-server https://vpn.carino.systems --authkey hskey-2", self.calls())
        self.assertFalse(os.path.exists("/etc/wireguard/carino.conf"))
        self.assertIn("wg_public_key", self.seen[0][1])   # offered, the service ignores it for Headscale

    def test_wireguard_client(self):
        self.answer["kind"] = "wireguard"
        self.activate()
        conf, key = self.wg_conf(), self.state()["wg_private"]
        self.assertIn(f"PrivateKey = {key}", conf)
        self.assertIn("Address = 10.215.3.7/32", conf)
        self.assertIn("Endpoint = vpn.carino.systems:51820", conf)
        self.assertNotIn(key, json.dumps(self.seen))              # the private key never leaves the machine
        self.assertEqual(stat.S_IMODE(os.stat("/etc/wireguard/carino.conf").st_mode), 0o600)
        self.assertIn("wg-quick up /etc/wireguard/carino.conf", self.calls())
        self.assertNotIn("tailscale up", self.calls())

    def test_vpn_off_still_activates(self):
        self.answer["vpn"] = False
        self.activate()
        self.assertNotIn("tailscale up", self.calls())
        self.assertFalse(os.path.exists("/etc/wireguard/carino.conf"))
        self.assertEqual(self.state()["token"], "tok-123")

    def test_remote_none_leaves_the_vpn(self):
        self.activate()
        code, out = self.run_("remote", "none")
        self.assertEqual(code, 0, out)
        self.assertIn("tailscale down", self.calls())
        self.assertIn("chage -E 0 carino-support", self.calls())
        self.assertEqual(self.kv("mode")["mode"], "none")

    def test_client_moved_to_wireguard_and_removed(self):
        self.activate()                                           # on Headscale
        self.answer["kind"] = "wireguard"                         # Carino moves the client
        code, out = self.run_("checkin")
        self.assertEqual(code, 0, out)
        self.assertIn("tailscale logout", self.calls())
        self.assertIn("Address = 10.215.3.7/32", self.wg_conf())
        self.assertEqual(self.seen[-1][0], "/api/vpn")
        self.assertIn("public_key", self.seen[-1][1])
        n = len(self.seen)
        self.run_("checkin")                                      # already on it: no new address asked for
        self.assertEqual([p for p, _b in self.seen[n:]], ["/api/checkin"])
        self.answer["vpn"] = False                                # the licence turns the VPN off
        self.run_("checkin")
        self.assertFalse(os.path.exists("/etc/wireguard/carino.conf"))
        self.answer["vpn"] = True
        self.run_("checkin")                                      # and back on
        self.assertTrue(os.path.exists("/etc/wireguard/carino.conf"))
        code, out = self.run_("remove", "--yes")
        self.assertEqual(code, 0, out)
        self.assertIn("Licence removed", out)
        self.assertFalse(os.path.exists("/etc/wireguard/carino.conf"))
        self.assertNotIn("wg_private", self.state())
        self.assertEqual(self.seen[-1][0], "/api/release")

    def test_no_ssh_passwords_from_the_support_vpn(self):
        subprocess.run(["ssh-keygen", "-A"], capture_output=True)
        def pw(addr):
            r = subprocess.run(["sshd", "-T", "-C", f"addr={addr},user=carino-support,host=x,laddr=10.0.0.1,lport=22"],
                               capture_output=True, text=True)
            return next((ln.split()[1] for ln in r.stdout.splitlines() if ln.lower().startswith("passwordauthentication")), r.stderr)
        self.assertEqual(pw("10.214.1.5"), "no")    # Carino staff over WireGuard: key or certificate
        self.assertEqual(pw("10.215.3.7"), "no")
        self.assertEqual(pw("100.64.0.5"), "no")    # and over Headscale, IPv4 or IPv6
        self.assertEqual(pw("fd7a:115c:a1e0::5"), "no")
        self.assertEqual(pw("fd12:3456::20"), "yes")  # a local IPv6 (ULA) address keeps them
        self.assertEqual(pw("192.168.0.20"), "yes")  # the local network keeps passwords
        self.assertEqual(pw("203.0.113.9"), "no")


class SupportCommands(unittest.TestCase):
    """carino-support's changes are waited for past the old 60 s limit and never stopped halfway (run_support)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        fake_bin(self.tmp, "sudo", '[ "$1" = -n ] && shift; exec "$@"')
        self.path, self.glib, self.still_after = os.environ["PATH"], M.GLib, M.STILL_AFTER
        os.environ["PATH"] = self.tmp + ":" + self.path
        self.stills = []
        M.GLib = type("G", (), {"idle_add": staticmethod(lambda f, *a: f(*a))})
        M.STILL_AFTER = 1

    def tearDown(self):
        os.environ["PATH"], M.GLib, M.STILL_AFTER = self.path, self.glib, self.still_after
        shutil.rmtree(self.tmp)

    def test_slow_command_finishes_and_says_still_working(self):
        ok, out = M.run_support("sh", "-c", "sleep 2; echo done", still=lambda: self.stills.append(1))
        self.assertEqual((ok, out), (True, "done"))
        self.assertEqual(self.stills, [1])

    def test_quick_command_says_nothing_more(self):
        ok, out = M.run_support("sh", "-c", "echo fine", still=lambda: self.stills.append(1))
        self.assertEqual((ok, out, self.stills), (True, "fine", []))

    def test_failure_shows_its_error(self):
        ok, out = M.run_support("sh", "-c", "echo partly; echo broken >&2; exit 3")
        self.assertFalse(ok)
        self.assertEqual(out, "partly\nbroken")

    def test_never_stopped_after_the_limit(self):
        mark = os.path.join(self.tmp, "finished")
        ok, out = M.run_support("sh", "-c", f"sleep 3; echo late; touch {mark}", limit=2)
        self.assertFalse(ok)
        self.assertTrue(out.startswith("Still working after"))
        for _ in range(50):
            if os.path.exists(mark):
                break
            time.sleep(0.1)
        self.assertTrue(os.path.exists(mark), "the command was stopped instead of left to finish")

    def test_licence_commands_use_it(self):
        with open(MENU, encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn('run("carino-support", "remove"', text)
        self.assertNotIn("timeout=180", text)


class RdpSwitch(unittest.TestCase):
    def test_agreed_parts(self):
        carino = {"mode": "carino", "monitoring": "on"}
        # What carino-support wrote is kept, backup included; only rdp changes.
        self.assertEqual(M.agreed_parts(dict(carino, agreed="rustdesk,ssh,vpn,monitoring"), True),
                         "rustdesk,ssh,vpn,monitoring,rdp")
        self.assertEqual(M.agreed_parts(dict(carino, agreed="rustdesk,ssh,vpn,backup,rdp"), False),
                         "rustdesk,ssh,vpn,backup")
        self.assertEqual(M.agreed_parts(dict(carino, agreed="rdp"), False), "none")
        self.assertEqual(M.agreed_parts(dict(carino, agreed="none"), True), "rdp")

    def test_shown_only_when_carino_support_says(self):
        m = {"mode": "carino", "rdp": "on", "agreed": "rustdesk,ssh,vpn,rdp"}
        self.assertTrue(M.rdp_switch_shown(m, True))
        self.assertFalse(M.rdp_switch_shown(m, False))
        self.assertFalse(M.rdp_switch_shown(dict(m, mode="public"), True))
        # An older carino-support writes neither: the switch couldn't show or take back what was agreed.
        self.assertFalse(M.rdp_switch_shown({"mode": "carino"}, True))
        self.assertFalse(M.rdp_switch_shown({"mode": "carino", "rdp": "on"}, True))
        self.assertFalse(M.rdp_switch_shown({"mode": "carino", "agreed": "rustdesk"}, True))


class Rdp(unittest.TestCase):
    RDP = "/usr/libexec/carino-rdp"
    KEYS = ["/etc/xrdp/cert.pem", "/etc/xrdp/key.pem", "/etc/xrdp/rsakeys.ini"]

    def digest(self):
        import hashlib
        out = []
        for k in self.KEYS:
            with open(k, "rb") as f:
                out.append(hashlib.sha256(f.read()).hexdigest())
        return out

    def test_keys_made_on_the_machine(self):
        code, out = sh(self.RDP)                                  # the build: no keys left in the image
        self.assertEqual(code, 0, out)
        for k in self.KEYS:
            self.assertFalse(os.path.exists(k), k)
        with open("/etc/xrdp/xrdp.ini") as f:
            self.assertIn("\nsecurity_layer=tls\n", f.read())
        code, out = sh(self.RDP, "keys")                          # before xrdp first starts
        self.assertEqual(code, 0, out)
        import grp
        for k in self.KEYS:
            st = os.stat(k)
            self.assertGreater(st.st_size, 0, k)
            self.assertEqual(stat.S_IMODE(st.st_mode), 0o640, k)
            self.assertEqual(grp.getgrgid(st.st_gid).gr_name, "xrdp", k)
        first = self.digest()
        sh(self.RDP, "keys")                                      # later starts keep them
        self.assertEqual(self.digest(), first)
        with open("/usr/lib/systemd/system/xrdp.service.d/10-carino-keys.conf") as f:
            self.assertIn("ExecStartPre=/usr/libexec/carino-rdp keys", f.read())


def pwd_uid(name):
    import pwd
    return pwd.getpwnam(name).pw_uid


class Wallpaper(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        fake_bin(self.bin, "feh", 'echo "feh $*"')
        fake_bin(self.bin, "xsetroot", 'echo "xsetroot $*"')
        self.env = dict(os.environ, PATH=self.bin + ":" + os.environ["PATH"], HOME=self.tmp,
                        XDG_CONFIG_HOME=os.path.join(self.tmp, "cfg"))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def screen(self, w, h):
        fake_bin(self.bin, "xrandr", f'echo "Screen 0: minimum 8 x 8, current {w} x {h}, maximum 32767 x 32767"\n'
                                     f'echo "HDMI-1 connected primary {w}x{h}+0+0 (normal) 0mm x 0mm"')

    def wall(self, *a):
        return sh(WALLPAPER, *a, env=self.env)

    def test_shape_picks_canvas(self):
        for (w, h), canvas in {(1920, 1080): "3840x2160", (3840, 2160): "3840x2160", (1920, 1200): "1920x1200",
                               (2560, 1080): "2560x1080", (3440, 1440): "2560x1080",
                               (1080, 1920): "1080x1920"}.items():
            self.screen(w, h)
            code, out = self.wall()
            self.assertEqual(code, 0, out)
            self.assertIn(f"/{canvas}/carino-01-sharp-gold.png", out, f"{w}x{h}")

    def test_choose_next_and_plain(self):
        self.screen(1920, 1080)
        names = self.wall("--list")[1].split()
        self.assertEqual(len(names), 10)
        self.assertIn("carino-04-contour", self.wall("carino-04-contour")[1])
        self.assertIn(names[names.index("carino-04-contour") + 1], self.wall("--next")[1])
        self.assertIn("xsetroot", self.wall("none")[1])
        self.assertEqual(self.wall("--next")[1].strip(), "")    # plain stays plain
        self.assertNotEqual(self.wall("no-such")[0], 0)
        self.assertIn("carino-10-daylight", self.wall("carino-10-daylight")[1])
        self.assertIn(names[0], self.wall("--next")[1])          # wraps around

    def test_path_for_glance(self):
        self.screen(2560, 1080)
        code, out = self.wall("--path")
        self.assertEqual((code, out.strip()), (0, "/usr/share/backgrounds/carino/2560x1080/carino-01-sharp-gold.png"))
        self.assertNotIn("feh", out)                    # only says, shows nothing
        self.wall("none")
        self.assertEqual(self.wall("--path"), (0, ""))  # plain: no picture

    def test_every(self):
        self.screen(1920, 1080)
        self.assertIn("every=30", self.wall("--status")[1])
        self.assertEqual(self.wall("--every", "5")[0], 0)
        self.assertIn("every=5", self.wall("--status")[1])
        self.assertNotEqual(self.wall("--every", "soon")[0], 0)


class MenuKey(unittest.TestCase):
    def test_key_signals_the_running_menu(self):
        # The Windows key only signals the menu that runs all session (SIGUSR1); no Python starts.
        rt = tempfile.mkdtemp()
        menu = subprocess.Popen(["bash", "-c", "exec -a carino-menu sleep 30"])
        try:
            with open(os.path.join(rt, "carino-menu.pid"), "w") as f:
                f.write(str(menu.pid))
            t = time.monotonic()
            code, out = sh("/usr/libexec/carino-menu-key", env=dict(os.environ, XDG_RUNTIME_DIR=rt))
            self.assertEqual(code, 0, out)
            self.assertEqual(menu.wait(5), -signal.SIGUSR1)   # sleep dies of the signal the menu catches
            self.assertLess(time.monotonic() - t, 1)
        finally:
            menu.kill()
            shutil.rmtree(rt)


class StartScreen(unittest.TestCase):
    """The parts of Start, the quick panel and Glance that aren't drawing."""

    def setUp(self):
        self.run = M.run

    def tearDown(self):
        M.run = self.run

    def test_call_windows(self):
        lx = ("0x01e00004  0 us.zoom.Zoom.zoom        kiosk Zoom Workplace\n"
              "0x01e0000a  0 us.zoom.Zoom.zoom        kiosk Zoom Meeting\n"
              "0x02200003  0 org.gnome.Epiphany.Epiphany kiosk Meeting notes - Web\n"
              "0x02400003  0 rustdesk.rustdesk        kiosk RustDesk\n")
        self.assertEqual(M.call_windows(lx), [("0x01e0000a", "Zoom Meeting")])   # a browser page about a meeting isn't one
        self.assertEqual(M.call_windows(""), [])

    def test_open_windows(self):
        lx = ("0x01e00004  0 us.zoom.Zoom.zoom        kiosk Zoom Workplace\n"
              "0x02200003  0 org.gnome.Epiphany.Epiphany kiosk Meeting notes - Web\n"
              "0x02600003  0 xterm.XTerm              kiosk Carino terminal\n"
              "0x00a00003  0 carino-menu.Carino-menu  kiosk Carino menu\n"
              "0x00c00003  0 carino-notice.Carino-notice kiosk Carino\n"
              "0x00e00003 -1 feh.feh                  kiosk feh\n")
        self.assertEqual(M.open_windows(lx), [("0x01e00004", "us.zoom.Zoom", "Zoom Workplace"),
                                              ("0x02200003", "org.gnome.Epiphany", "Meeting notes - Web"),
                                              ("0x02600003", "xterm", "Carino terminal")])
        self.assertEqual(M.open_windows(""), [])

    def test_home_tiles(self):
        with tempfile.TemporaryDirectory() as d:
            own, image = os.path.join(d, "own.conf"), os.path.join(d, "image.conf")
            with open(image, "w") as f:
                f.write("# comment | https://www.youtube.com/x\n"
                        "Noticias | https://www.youtube.com/@noticias\n"
                        "Misa|https://youtu.be/abc123\n"
                        "Otro sitio | https://example.org/video\n"      # not YouTube: left out
                        "sin enlace\n"
                        " | https://www.youtube.com/@nameless\n")
            self.assertEqual(M.home_tiles((own, image)), [("Noticias", "https://www.youtube.com/@noticias"),
                                                          ("Misa", "https://youtu.be/abc123")])
            with open(own, "w") as f:                                    # the device's own list wins
                f.write("Recetas | https://m.youtube.com/results?search_query=recetas\n")
            self.assertEqual([n for n, _l in M.home_tiles((own, image))], ["Recetas"])
            self.assertEqual(M.home_tiles((os.path.join(d, "none"),)), [])
        image_tiles = M.home_tiles(("/src/files/purposes/home/usr/share/carino-home/tiles.conf",))
        self.assertEqual(len(image_tiles), 6)                            # the image's own six are all valid

    def test_device_name(self):
        host = M.GLib.get_host_name().split(".")[0]
        with tempfile.TemporaryDirectory() as d:
            info = os.path.join(d, "machine-info")
            self.assertEqual(M.device_name(info), host)                       # no file: the hostname
            with open(info, "w") as f:
                f.write('PRETTY_HOSTNAME="Sala de juntas 2"\n')
            self.assertEqual(M.device_name(info), f"Sala de juntas 2 ({host})")
            with open(info, "w") as f:
                f.write(f'PRETTY_HOSTNAME="{host.upper()}"\n')
            self.assertEqual(M.device_name(info), host)                       # the same name isn't repeated

    def test_spaced_id(self):
        self.assertEqual(M.spaced_id("123456789"), "123 456 789")
        self.assertEqual(M.spaced_id("1234567890"), "1 234 567 890")
        self.assertEqual(M.spaced_id(""), "")

    def test_device_status_rows(self):
        def fake(*c, **k):
            if c[:2] == ("nmcli", "-t") and "device" in c and "wifi" not in c:
                return True, "ethernet:connected:Wired 1"
            if "CONNECTIVITY" in c:
                return True, "full"
            if c[:1] == ("pactl",) and "sinks" in c:
                return True, json.dumps([{"name": "alsa_output.analog-stereo", "description": "(null)", "volume": {"x": {"value_percent": "40%"}}}])
            if c[:1] == ("pactl",) and "sources" in c:
                return True, "[]"
            if c[:1] == ("pactl",) and "cards" in c:
                return True, "[]"
            if c[:2] == ("pactl", "get-default-sink"):
                return True, "alsa_output.analog-stereo"
            return True, ""
        M.run = fake
        rows = {r[1]: r for r in M.device_status()}
        self.assertEqual(list(rows), ["Network", "Speaker", "Microphone", "Remote support"])
        self.assertIn("Cable", rows["Network"][2])
        self.assertEqual(rows["Speaker"][2], "Built-in speakers · 40%")   # "(null)" never shows
        self.assertEqual(rows["Microphone"][2], "No microphone found")
        self.assertTrue(rows["Microphone"][3])                            # marked as a problem
        self.assertEqual(rows["Remote support"][4], "licence")


class AdminTerminal(unittest.TestCase):
    """Settings › Logs › Open a terminal: su as the administrator first, never a shell as the kiosk user."""

    class Fake:
        def __init__(self):
            self.launched, self.messages = None, []

        def launch(self, *cmd):
            self.launched = cmd

        def message(self, text, error=False):
            self.messages.append((text, error))

    def setUp(self):
        self.saved = (M.grp.getgrnam, M.shutil.which)
        M.shutil.which = lambda name: "/usr/bin/" + name

    def tearDown(self):
        M.grp.getgrnam, M.shutil.which = self.saved

    def test_su_as_the_admin(self):
        M.grp.getgrnam = lambda g: type("G", (), {"gr_mem": ["carino", "other"]})()
        f = self.Fake()
        M.Menu.admin_terminal(f)
        self.assertEqual(f.launched[0], "xterm")
        script = f.launched[-1]
        self.assertEqual(f.launched[-3:-1], ("sh", "-c"))
        self.assertTrue(script.endswith("exec su -l carino"), script)

    def test_no_admin(self):
        def nogroup(_g):
            raise KeyError("wheel")
        for getgr in (nogroup, lambda g: type("G", (), {"gr_mem": []})()):
            M.grp.getgrnam = getgr
            f = self.Fake()
            M.Menu.admin_terminal(f)
            self.assertIsNone(f.launched)
            self.assertTrue(f.messages and f.messages[0][1])


def load_voice():
    loader = importlib.machinery.SourceFileLoader("carino_voice", "/src/files/purposes/home/usr/libexec/carino-voice")
    spec = importlib.util.spec_from_loader("carino_voice", loader)
    v = importlib.util.module_from_spec(spec)
    loader.exec_module(v)
    return v


class HomeVoice(unittest.TestCase):
    """Carino Home's voice: deciding (no microphone, Whisper or model here: what was heard is given as text)."""
    TILES = [("Noticias", "https://www.youtube.com/@n"), ("Misa", "https://youtu.be/m"), ("Recetas", "https://youtu.be/r")]

    @classmethod
    def setUpClass(cls):
        cls.V = load_voice()

    def decide(self, text, embedder=None):
        return self.V.decide(text, self.TILES, embedder, 0.55, 0.03)[:2]

    def test_rules(self):
        for said, want in (("Súbele.", ("volume_up", "")), ("más fuerte por favor", ("volume_up", "")),
                           ("¡Bájale!", ("volume_down", "")), ("espérate tantito", ("pause", "")),
                           ("ponme las noticias", ("play_tile", "Noticias")), ("Pone la misa.", ("play_tile", "Misa")),
                           ("busca la misa", ("play_tile", "Misa")),
                           ("busca recetas de pollo", ("search", "recetas de pollo")),
                           ("busca videos de mariachi", ("search", "mariachi")),
                           ("qué hora es", ("time", "")), ("apaga la tele", ("shutdown", ""))):
            self.assertEqual(self.decide(said), want, said)

    def test_unsure_does_nothing(self):
        # No embedding model (rules only): what the rules don't know is none, never a guess
        self.assertEqual(self.decide("apágale a la luz de la cocina"), ("none", ""))
        self.assertEqual(self.decide("gracias"), ("none", ""))
        self.assertEqual(self.decide(""), ("nothing", ""))

    def test_by_meaning(self):
        class Fake:   # one axis per command: what's close to (1, 0, 0) is volume_up
            examples = [("volume_up", [1.0, 0.0, 0.0]), ("pause", [0.0, 1.0, 0.0]), ("watch", [0.0, 0.0, 1.0])]

            def ready(self):
                return True

            def embed(self, texts):
                return [{"no oigo nada": [0.99, 0.141, 0.0], "a mitad": [0.7071, 0.7071, 0.0],
                         "quiero ver la misa de hoy": [0.0, 0.2, 0.98]}[t] for t in texts]
        self.assertEqual(self.decide("no oigo nada", Fake()), ("volume_up", ""))
        self.assertEqual(self.decide("a mitad", Fake()), ("none", ""))          # too close to call: nothing
        self.assertEqual(self.decide("quiero ver la misa de hoy", Fake()), ("play_tile", "Misa"))

    def test_yes_and_time(self):
        for yes in ("sí", "Sí, apágala.", "claro", "ándale"):
            self.assertTrue(self.V.YES_RX.fullmatch(self.V.norm(yes)), yes)
        for no in ("no", "todavía no", "espérate"):
            self.assertFalse(self.V.YES_RX.fullmatch(self.V.norm(no)), no)
        D = __import__("datetime").datetime
        self.assertEqual(self.V.say_time(D(2026, 12, 6, 16, 20)), "Son las cuatro y 20 de la tarde.")
        self.assertEqual(self.V.say_time(D(2026, 12, 6, 13, 0)), "Es la una en punto de la tarde.")
        self.assertEqual(self.V.say_time(D(2026, 12, 6, 9, 30)), "Son las nueve y media de la mañana.")

    def test_examples_cover_every_command(self):
        with open("/src/files/purposes/home/usr/share/carino-home/voice-examples.tsv", encoding="utf-8") as f:
            rows = [line.split("\t")[0] for line in f if line.strip() and not line.startswith("#")]
        for action in ("volume_up", "volume_down", "mute", "pause", "play", "next", "home", "time", "help",
                       "suspend", "shutdown", "watch", "none"):
            self.assertIn(action, rows)


class AskHelp(unittest.TestCase):
    """Carino Home's Help button and "ayuda": carino-support ask-help (as root), its exit code read as what to say;
    the Licence and support page when Carino can't be told (an older carino-support without the command too)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.args = os.path.join(self.tmp, "args")
        fake_bin(self.tmp, "sudo", '[ "$1" = -n ] && shift; exec "$@"')
        self.path = os.environ["PATH"]
        os.environ["PATH"] = self.tmp + ":" + self.path

    def tearDown(self):
        os.environ["PATH"] = self.path
        shutil.rmtree(self.tmp)

    def support(self, code, out="Carino got the request for help (at 10:00)"):
        fake_bin(self.tmp, "carino-support", f'printf "%s\\n" "$@" > {self.args}; echo "{out}"; exit {code}')

    def test_exit_codes(self):
        for code, want in ((0, "sent"), (4, "again"), (1, "failed"), (2, "failed")):
            self.support(code)
            self.assertEqual(M.ask_help()[0], want, code)
        with open(self.args) as f:
            self.assertEqual(f.read().split("\n")[:1], ["ask-help"])

    def test_note_is_passed(self):
        self.support(0)
        outcome, out = M.ask_help("Por voz: «ayuda»")
        self.assertEqual(outcome, "sent")
        self.assertIn("Carino got", out)
        with open(self.args) as f:
            self.assertEqual(f.read().split("\n")[:3], ["ask-help", "--note", "Por voz: «ayuda»"])

    def test_messages_in_spanish(self):
        with open(os.path.join(I18N, "es.json"), encoding="utf-8") as f:
            es = json.load(f)
        self.assertEqual(es["Carino has been told. Someone will be in touch with you soon."],
                         "Le avisé a Carino. Pronto se comunicarán contigo.")

    def test_voice_says_how_it_went(self):
        V = load_voice()
        pages, said, shown = [], [], []
        v = V.Voice.__new__(V.Voice)
        v.tiles = []
        v.panel = type("P", (), {"show": lambda _s, *a, **k: shown.append(a[0])})()
        v.mouth = type("Mo", (), {"say": lambda _s, t: said.append(t)})()
        saved = V.menu
        V.menu = pages.append
        try:
            for outcome, words, page in (("sent", "Le avisé a Carino.", []), ("again", "Carino ya sabe", []),
                                         ("failed", "No pude avisarle a Carino.", ["page licence"])):
                pages.clear()
                notes = []
                v.m = type("Me", (), {"ask_help": staticmethod(lambda n, o=outcome: notes.append(n) or (o, ""))})()
                v.act("help", "", "necesito ayuda")
                self.assertTrue(said[-1].startswith(words), said[-1])
                self.assertEqual(pages, page)
                self.assertEqual(notes, ["Por voz: «necesito ayuda»"])
            self.assertEqual(shown[0], "Avisando a Carino…")
        finally:
            V.menu = saved


class Theme(unittest.TestCase):
    def test_openbox_uses_carino(self):
        ns = {"o": "http://openbox.org/3.4/rc"}
        rc = ET.parse("/usr/share/carino-kiosk/openbox-rc.xml")
        self.assertEqual(rc.find("o:theme/o:name", ns).text, "Carino")
        themerc = open("/usr/share/themes/Carino/openbox-3/themerc").read()
        for key in ("window.active.border.color: #eab308", "osd.bg.color: #14110a", "menu.items.active.bg.color"):
            self.assertIn(key, themerc)

    def test_menu_css_parses(self):
        from gi.repository import Gtk
        prov = Gtk.CssProvider()
        prov.load_from_data(M.CSS)   # raises on a CSS error

    def test_wallpapers_complete(self):
        base = "/usr/share/backgrounds/carino"
        canvases = sorted(d for d in os.listdir(base) if "x" in d)
        self.assertEqual(canvases, ["1080x1920", "1920x1200", "2560x1080", "3840x2160"])
        sets = {d: sorted(os.listdir(os.path.join(base, d))) for d in canvases}
        self.assertTrue(all(s == sets["3840x2160"] for s in sets.values()), "every canvas holds the same designs")


if __name__ == "__main__":
    unittest.main()
