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
CHECKIN = "/usr/libexec/carino-checkin"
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

    def test_checkin_print(self):
        code, out = sh(CHECKIN, "--print")
        self.assertEqual(code, 0, out)
        d = json.loads(out)
        for k in ("host", "os", "cpu", "ram_gb", "storage", "interfaces"):
            self.assertIn(k, d)
        self.assertGreater(d["cpu"]["threads"], 0)
        self.assertGreater(d["ram_gb"], 0)


class Support(unittest.TestCase):
    """carino-support as root, on this container's throwaway state."""

    def setUp(self):
        os.makedirs(STATE, exist_ok=True)
        os.makedirs(KIOSK_RD, exist_ok=True)
        with open(os.path.join(KIOSK_RD, "RustDesk.toml"), "w") as f:
            f.write("id = '987654321'\nsalt = 'x'\n\n[keys_confirmed]\n")
        shutil.chown(KIOSK_RD, "kiosk", "kiosk")
        shutil.chown("/var/home/kiosk", "kiosk", "kiosk")   # as on a device: its home is its own

    def tearDown(self):
        sh(SUPPORT, "remote", "none")
        for f in ("licence", "rustdesk-password"):
            try:
                os.remove(os.path.join(STATE, f))
            except OSError:
                pass

    def licence(self, kind="online"):
        with open(os.path.join(STATE, "licence"), "w") as f:
            f.write(f"key=CARI-TEST\ntype={kind}\nstate=active\n")

    def test_bad_key_refused_offline(self):
        code, out = sh(SUPPORT, "activate", "CARI-AAAA-BBBB-CCCC-DDDD", "--yes")
        self.assertNotEqual(code, 0)
        self.assertIn("not valid", out)

    def test_remote_needs_licence(self):
        code, out = sh(SUPPORT, "remote", "carino", "--yes")
        self.assertNotEqual(code, 0)

    def test_rustdesk_password_lifecycle(self):
        self.licence()
        code, out = sh(SUPPORT, "remote", "carino", "--yes")
        self.assertEqual(code, 0, out)
        pw = open(os.path.join(STATE, "rustdesk-password")).read()
        self.assertRegex(pw, r"^[A-Za-z0-9]{16}$")
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(STATE, "rustdesk-password")).st_mode), 0o600)
        toml = open(os.path.join(KIOSK_RD, "RustDesk.toml")).read()
        self.assertTrue(toml.startswith(f"password = '{pw}'\n"), toml)
        self.assertIn("id = '987654321'", toml)
        self.assertFalse(os.path.exists("/etc/skel/.var/app/com.rustdesk.RustDesk/config/rustdesk/RustDesk.toml")
                         and "password" in open("/etc/skel/.var/app/com.rustdesk.RustDesk/config/rustdesk/RustDesk.toml").read())
        # The same password on a second run; masked in --print
        sh(SUPPORT, "remote", "carino", "--yes")
        self.assertEqual(open(os.path.join(STATE, "rustdesk-password")).read(), pw)
        d = json.loads(sh(CHECKIN, "--print")[1])
        self.assertEqual(d.get("rustdesk_password"), "(set)")
        self.assertEqual(d.get("rustdesk_id"), "987654321")
        # Leaving Carino mode removes it everywhere
        code, out = sh(SUPPORT, "remote", "none")
        self.assertEqual(code, 0, out)
        self.assertFalse(os.path.exists(os.path.join(STATE, "rustdesk-password")))
        self.assertNotIn("password", open(os.path.join(KIOSK_RD, "RustDesk.toml")).read())
        self.assertNotIn("rustdesk_password", json.loads(sh(CHECKIN, "--print")[1]))

    def test_rustdesk_id_encrypted(self):
        # RustDesk 1.2+ keeps the ID encrypted (enc_id): carino-checkin asks RustDesk (--get-id), as the
        # kiosk account, and keeps the answer for when RustDesk can't be asked.
        with open(os.path.join(KIOSK_RD, "RustDesk.toml"), "w") as f:
            f.write("enc_id = '00abcdef'\nsalt = 'x'\n")
        fake = "/usr/local/bin/flatpak"
        with open(fake, "w") as f:
            f.write('#!/bin/sh\n[ "$(id -un)" = kiosk ] || exit 1\n'
                    'case "$*" in *--get-id*) echo "[INFO] starting"; echo 123456789 ;; esac\n')
        os.chmod(fake, 0o755)
        try:
            self.assertEqual(sh(CHECKIN, "--rustdesk-id")[1].strip(), "123456789")
            self.assertEqual(json.loads(sh(CHECKIN, "--print")[1]).get("rustdesk_id"), "123456789")
        finally:
            os.remove(fake)
        self.assertEqual(sh(CHECKIN, "--rustdesk-id")[1].strip(), "123456789")   # kept from before
        os.remove(os.path.join(STATE, "rustdesk-id"))

    def test_logs_arguments(self):
        self.assertNotEqual(sh(SUPPORT, "logs", "everything")[0], 0)
        self.assertNotEqual(sh(SUPPORT, "logs", "problems", "99999")[0], 0)
        self.assertNotEqual(sh(SUPPORT, "logs", "problems", "-5")[0], 0)


class LicenceKey(unittest.TestCase):
    def test_capitals_and_dashes(self):
        self.assertEqual(M.format_key("cari"), "CARI")
        self.assertEqual(M.format_key("carix"), "CARI-X")
        self.assertEqual(M.format_key(" cari abcd-efgh_ijkl mnpq extra"), "CARI-ABCD-EFGH-IJKL-MNPQ")
        self.assertEqual(M.format_key("CARI-"), "CARI")
        self.assertEqual(M.format_key(""), "")


class SupportVPN(unittest.TestCase):
    """carino-support activate / check-in / remove against a stand-in licence service that answers as Carino's
    does for a client on Headscale, on WireGuard, or with the VPN off. systemctl, tailscale and wg are stand-ins
    that record what they are asked (no systemd in the container)."""
    B32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
    WG = {"address": "10.215.3.7/32", "server_public_key": "S" * 43 + "=", "endpoint": "vpn.carino.systems:51820",
          "allowed_ips": "10.214.0.0/15", "keepalive": 25}

    @classmethod
    def key(cls):
        import hashlib
        body = "CARI" + "ABCDEFGHJKMNPQR"
        return body + cls.B32[int(hashlib.sha256(body.encode()).hexdigest()[:2], 16) % 32]

    def setUp(self):
        import http.server
        import threading
        self.tmp = tempfile.mkdtemp()
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        log = os.path.join(self.tmp, "calls")
        fake_bin(self.bin, "systemctl", f'echo "systemctl $*" >> {log}\nu=${{@: -1}}\n'
                 f'case "$*" in *is-active*|*is-enabled*) [ -e {self.tmp}/on-$u ] ;; '
                 f'*--now*disable*|disable*--now*) rm -f {self.tmp}/on-$u ;; '
                 f'*restart*|*enable*--now*|*start*) touch {self.tmp}/on-$u ;; esac')
        fake_bin(self.bin, "tailscale", f'echo "tailscale $*" >> {log}\ncase "$1" in '
                 'up) mkdir -p /var/lib/tailscale; echo x > /var/lib/tailscale/tailscaled.state ;; '
                 'logout) rm -f /var/lib/tailscale/tailscaled.state ;; ip) echo 100.64.0.9 ;; '
                 'status) echo \'{"BackendState":"Running"}\' ;; esac')
        fake_bin(self.bin, "wg", 'case "$1" in genkey) head -c 32 /dev/urandom | base64 ;; '
                 'pubkey) sha256sum | head -c 64 | xxd -r -p | base64 ;; esac')
        fake_bin(self.bin, "systemd-run", "true")
        self.seen, self.vpn = [], {"kind": "headscale", "on": True}
        test = self

        class Licence(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                test.seen.append((self.path, body))
                kind, on = test.vpn["kind"], test.vpn["on"]
                if self.path == "/api/activate":
                    out = {"org": "Grupo Convento", "site": "Rooms", "expires": "2027-11-23", "state": "active",
                           "message": "Licensed", "token": "tok-123", "device": "d1", "authkey": None}
                    if on and kind == "headscale":
                        out["authkey"] = "hskey-1"
                    elif on and body.get("wg_public_key"):
                        out["wireguard"] = test.WG
                elif self.path == "/api/vpn":
                    out = {"wireguard": test.WG} if kind == "wireguard" else {"authkey": "hskey-2"}
                else:   # check-in
                    out = {"state": "active", "message": "Licensed", "policy": {"vpn": on, "vpn_kind": kind}}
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
            f.write("id = '987654321'\n")

    def tearDown(self):
        sh(SUPPORT, "remove", "--yes", env=self.env)   # while the stand-in still answers its release
        self.srv.shutdown()
        self.srv.server_close()
        for f in ("/etc/wireguard/carino.conf", "/var/lib/tailscale/tailscaled.state"):
            try:
                os.remove(f)
            except OSError:
                pass
        for f in ("licence", "device-token", "mode", "wg-private.key", "rustdesk-password"):
            try:
                os.remove(os.path.join(STATE, f))
            except OSError:
                pass
        shutil.rmtree(self.tmp)

    def calls(self):
        try:
            with open(os.path.join(self.tmp, "calls")) as f:
                return f.read()
        except OSError:
            return ""

    def activate(self):
        code, out = sh(SUPPORT, "activate", self.key(), "--yes", env=self.env)
        self.assertEqual(code, 0, out)
        return out

    def wg_conf(self):
        with open("/etc/wireguard/carino.conf") as f:
            return f.read()

    def test_headscale_client(self):
        self.activate()
        self.assertIn("tailscale up --login-server https://vpn.carino.systems --authkey hskey-1", self.calls())
        self.assertFalse(os.path.exists("/etc/wireguard/carino.conf"))
        self.assertIn("wg_public_key", self.seen[0][1])   # offered, the service ignores it for Headscale

    def test_wireguard_client(self):
        self.vpn["kind"] = "wireguard"
        self.activate()
        conf, key = self.wg_conf(), open(os.path.join(STATE, "wg-private.key")).read().strip()
        self.assertIn(f"PrivateKey = {key}", conf)
        self.assertIn("Address = 10.215.3.7/32", conf)
        self.assertIn("Endpoint = vpn.carino.systems:51820", conf)
        self.assertNotIn(key, json.dumps(self.seen))              # the private key never leaves the machine
        self.assertEqual(stat.S_IMODE(os.stat("/etc/wireguard/carino.conf").st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(STATE, "wg-private.key")).st_mode), 0o600)
        self.assertIn("systemctl restart wg-quick@carino.service", self.calls())
        self.assertNotIn("tailscale up", self.calls())

    def test_vpn_off_still_activates(self):
        self.vpn["on"] = False
        out = self.activate()
        self.assertIn("not on Carino's support VPN", out)
        self.assertNotIn("tailscale up", self.calls())
        self.assertFalse(os.path.exists("/etc/wireguard/carino.conf"))
        self.assertTrue(os.path.exists(os.path.join(STATE, "device-token")))

    def test_client_moved_to_wireguard_and_removed(self):
        self.activate()                                           # on Headscale
        self.vpn["kind"] = "wireguard"                            # Carino moves the client
        code, out = sh(CHECKIN, env=self.env)
        self.assertEqual(code, 0, out)
        self.assertIn("tailscale logout", self.calls())
        self.assertIn("Address = 10.215.3.7/32", self.wg_conf())
        self.assertEqual(self.seen[-1][0], "/api/vpn")
        self.assertIn("public_key", self.seen[-1][1])
        n = len(self.seen)
        sh(CHECKIN, env=self.env)                                 # already on it: no new key asked for
        self.assertEqual([p for p, _b in self.seen[n:]], ["/api/checkin"])
        self.vpn["on"] = False                                    # the licence turns the VPN off
        sh(CHECKIN, env=self.env)
        self.assertFalse(os.path.exists("/etc/wireguard/carino.conf"))
        self.vpn["on"] = True
        sh(CHECKIN, env=self.env)                                 # and back on
        self.assertTrue(os.path.exists("/etc/wireguard/carino.conf"))
        code, out = sh(SUPPORT, "remove", "--yes", env=self.env)
        self.assertEqual(code, 0, out)
        self.assertFalse(os.path.exists("/etc/wireguard/carino.conf"))
        self.assertFalse(os.path.exists(os.path.join(STATE, "wg-private.key")))

    def test_no_ssh_passwords_from_the_wireguard_vpn(self):
        subprocess.run(["ssh-keygen", "-A"], capture_output=True)
        def pw(addr):
            r = subprocess.run(["sshd", "-T", "-C", f"addr={addr},user=carino-support,host=x,laddr=10.0.0.1,lport=22"],
                               capture_output=True, text=True)
            return next((ln.split()[1] for ln in r.stdout.splitlines() if ln.lower().startswith("passwordauthentication")), r.stderr)
        self.assertEqual(pw("10.214.1.5"), "no")    # Carino staff over WireGuard: key or certificate
        self.assertEqual(pw("10.215.3.7"), "no")
        self.assertEqual(pw("192.168.0.20"), "yes")  # the local network keeps passwords
        self.assertEqual(pw("203.0.113.9"), "no")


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
