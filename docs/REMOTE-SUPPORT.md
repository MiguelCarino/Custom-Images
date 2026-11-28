# Remote support

Every image ships the same way in for Carino support, all self-hosted and open source:

| Piece | In which images | What it does |
|---|---|---|
| **SSH certificates** | all (base) | The `carino-support` account logs in only with a short-lived certificate signed by Carino's support CA. It has passwordless sudo. |
| **Support VPN** | all (base) | Fedora's open-source `tailscale` client for Carino's Headscale (`vpn.carino.systems`), or plain WireGuard (`wireguard-tools`, `wg-quick@carino`) for a client on Carino's WireGuard trial. Off until joined. No logs go to Tailscale's servers. |
| **RustDesk** | images with a screen (desktop-common) | Flatpak, preset to `rus.carino.systems` and its public key. In Carino mode it also has an unattended password made for that device (below); otherwise someone at the screen accepts each session. |

Topo needs nothing on the machines: its monitor checks that they answer (ping, TCP, HTTP...).

**The Carino Support program** runs all of it: `/usr/bin/carino-support`, the same program Carino's customers
install on their own computers (Carino's repo `carino/carino-support`, closed source; its README). On the
appliances it runs as the `carino-support.service` (the daily check-in, the licence's policy, the VPN, backups)
and the kiosk's Carino menu runs its commands as root (`sudo -n carino-support …`). It isn't in this repo: the
build puts it into the base layer (`lib/carino-support.sh`): the release `CARINO_SUPPORT_VERSION` in
`config/build.conf` from Carino's Forgejo, checked against the release's checksums, or a checkout built on the
spot with `CARINO_SUPPORT_SRC=~/Git/carino-support ./build.sh build …` (`CARINO_SUPPORT_BIN=FILE` takes a
program built already). `tests/kiosk/run.sh` builds the checkout next to this repo when there is one.

The image holds **public values only** (`/usr/share/carino-support/`): the support CA's public key, the
VPN address, RustDesk's server and public key. No password or private key is shared between machines,
so one machine (or one leaked file) never opens the others.

## SSH rules on every image

`/etc/ssh/sshd_config.d/30-carino-support.conf`:

- Root can't log in over SSH.
- Passwords work **from the local network only** (10/8, 172.16/12, 192.168/16, link-local, ULA). From anywhere
  else, the support VPN included, it takes a key in `~/.ssh/authorized_keys` or a support certificate. The
  VPN's ranges that sit inside those (WireGuard's 10.214.0.0/15, Headscale's fd7a:115c:a1e0::/48) and
  Headscale's 100.64.0.0/10 are matched first, with no passwords: sshd keeps the first value it sees.
- A certificate from the support CA logs in **only as `carino-support`**: only that account has a
  principals file (`/usr/share/carino-support/principals/`), so the CA can't be used to log in as the
  customer's own accounts.
- `carino-rdp` (the remote desktop account, below) can never log in over SSH (`DenyUsers`).

## Remote desktop (RDP)

Since 2026-11-27 RDP is a part of the licence of its own (on, per client or per licence, on the licence service's
console), agreed to on its own on the machine. It gives Carino a **desktop session of its own**: openbox and a
terminal, as the `carino-rdp` account. It doesn't take over or show the person's screen (RustDesk does that), so it
works the same on every image (COSMIC/Hyprland, kiosk, headless).

- `carino-rdp` has **no sudo** and **no SSH**: admin work stays on SSH with support certificates.
- xrdp (with xorgxrdp) is installed in base and **never starts at boot**. While the licence has RDP on, the person
  agreed to it and the remote mode is Carino's, Carino Support first adds an nftables rule (table
  `inet carino_rdp`) that lets port 3389 in only on the support VPN's interfaces (`tailscale0`, `carino`) and
  loopback, then gives `carino-rdp` a new password made on the machine and starts xrdp. The password goes to Carino
  with the check-in, like RustDesk's, and staff see it on the machine's page in the console. When RDP goes off,
  Carino Support stops xrdp, locks the account, ends its sessions and removes the rule.
- `/usr/libexec/carino-rdp` (POST_SCRIPT) sets xrdp up at build: only the `carino-rdp` group may open a session
  (`AlwaysGroupCheck`, never root), the session is `/etc/xrdp/startwm.sh` (openbox and xterm), only TLS is
  allowed (`security_layer=tls`), and both xrdp services are disabled. It also deletes the key, certificate and
  `rsakeys.ini` the xrdp package made during the build, so no two machines share them.
- Each machine makes its own the first time xrdp starts: `xrdp.service.d/10-carino-keys.conf` runs
  `carino-rdp keys` before xrdp, which makes them only when they are missing, so later starts and image
  updates keep them.

Connect over the VPN with any RDP client (Remmina, FreeRDP, Windows' own): the machine's VPN address, user
`carino-rdp`, the password from the console. xrdp's certificate is made on the machine, so the client asks once to
trust it.

## Licence keys

A licence gives a device the right to Carino support, which includes monitoring. It never locks a
device: the appliance and its data are the customer's. When it expires the device shows a warning
(Start menu and Settings › Licence) with links to contact., licence. and shop.carino.systems, and
nothing is turned off.

Licences are made in **https://licence.carino.systems/admin** (VPN + Pocket ID passkey; beelink repo,
"Carino licensing"): tenants, then licences per tenant with a site, a number of machines and an
expiry date. The internal tenant **Carino Systems** (`carino`) is there from the start.

| Key | On the device (Windows key › Settings › Licence, or `sudo carino-support activate KEY`) |
|---|---|
| `CARI-XXXX-XXXX-XXXX-XXXX` | Sets everything up: activates at `licence.carino.systems/api/activate` (tenant, site, expiry, a 15-minute key for the tenant's own Headscale user, a machine token), joins the support VPN, switches to remote mode `carino` (RustDesk via rus.carino.systems, the SSH support account) and sends the first check-in. |
| `CISO-XXXX-XXXX-XXXX-XXXX` | Isolated organizations: checked on the device only, shown as **Isolated Supported Organization**. Nothing connects anywhere. |

The last character catches typos offline. Four characters inside are a tag made with the Beelink's
secret, so `beelink-licence verify KEY` tells a key Carino made from a made-up one. The device can't
check the tag, so an isolated key is only a label.

### Daily check-in (monitoring)

The service sends the device's host data once a day to
`licence.carino.systems/api/checkin`: name, make, model, serial, OS and image, processor (model, cores,
threads), memory, storage (each disk, free space), graphics, interfaces with addresses and MACs,
gateway, DNS, support-VPN address, uptime, a daily speed test, the remote mode, the RustDesk ID and, in Carino
mode, the RustDesk password below.
No other password, no key, no file and nothing a user typed. `sudo carino-support checkin --print` (or Settings › Licence › advanced › Show
what is sent) shows exactly that. The admin exports it per site as a Topo file; its devices have
stable ids (`cl-<tenant>-<machine>`), so importing a newer export into the same Topo network updates
them, and each carries a ping check on its support-VPN address.

**Headscale or WireGuard.** The licence service decides per client (its console: *Move to WireGuard*;
beelink `docs/WIREGUARD-TRIAL.md`). Activation sends the machine's WireGuard public key (made on the machine,
root-only in `/var/lib/carino-support/state.json`; the private key never leaves it) and joins whichever
the answer gives: a one-time Headscale key, or the machine's WireGuard address with the hub's settings
(written to `/etc/wireguard/carino.conf`, kept up by `wg-quick@carino`). A licence with the VPN off
activates without it. After every check-in the service applies the licence's policy, so a client Carino moves
switches at its next check-in (leaving the other VPN), and the VPN follows the licence being turned off or on. Removing the
licence leaves both and deletes the WireGuard key. SSH from the WireGuard range (`10.214.0.0/15`, inside
10.0.0.0/8) takes a key or support certificate, never a password, like the rest of the VPN.

Technicians can still join a device by hand with a raw Headscale key:
`sudo headscale preauthkeys create -u <user id> -e 1h`, then `sudo carino-support join <key> <name>`.

## Remote modes (the customer's choice)

**Licence first, then options.** Settings › Licence and support first asks for a choice: enter a
licence, or continue without one (`sudo carino-support nolicence`: recorded, everything stays off, a
licence can be entered later). Remote options only appear once there is a licence.

**Remote support starts off.** On a new device `carino-support-init.service` sets mode `none` on
first boot: the support account is disabled, RustDesk has no server and the kiosk keeps it closed.
Nothing else is possible until a licence is entered. Turning any mode on asks the person to agree
first: the menu shows a dialog, the command line asks at the terminal, and `--yes` says they already
did. Activating an online licence asks once for support (RustDesk and SSH, with the VPN) and monitoring, then
turns both on (`--agree remote,vpn,monitoring`; backup to Carino is not part of it on the appliances yet). Turning
something off happens at once, even when Carino can't be reached; Carino is told what was agreed when it can be.

| Mode | `sudo carino-support remote …` | Needs |
|---|---|---|
| `none` | Off: nobody can connect (the default) | nothing |
| `carino` | Carino supports the device: RustDesk via `rus.carino.systems`, the support account and VPN on | an online licence (CARI-) and agreement |
| `public` | Without Carino: RustDesk with RustDesk's public servers | a licence and agreement |
| `custom HOST KEY` | Without Carino: RustDesk with the customer's own server | a licence and agreement |

**Monitoring** (the daily check-in) has its own switch: `sudo carino-support monitoring on|off`, or
Settings › Remote support. On needs an online licence and agreement; off means the device sends
Carino nothing. **Remote desktop (RDP)** is agreed to on its own too: on the kiosk, the switch under it in
Licence and support (shown while the mode is `carino` and carino-support writes `rdp=` and `agreed=` to its mode
file) shows the RDP agreement and runs `sudo carino-support agree` with what the device already agreed to (`agreed=`),
plus or minus `rdp`; elsewhere `sudo carino-support agree …,rdp`.
`carino-support off` / `on` are short for `remote none` / `remote carino`. The mode is
rewritten into every account's RustDesk settings (only the server lines) and RustDesk restarts.
State: `/var/lib/carino-support/state.json` (root-only: the token and keys); `mode` and `licence` (key=value,
readable by everyone, no secrets) are written for the menu and the kiosk session. The mode file's `mode=` is
the person's choice; `rustdesk=off` is added while RustDesk has no server it may use (Carino's support not on
yet, or no licence for the chosen server): the kiosk session keeps RustDesk closed then, as for `mode=none`, and
the menu says so. An appliance set up by the
earlier `carino-support` script keeps its licence, mode and RustDesk password: the program takes them over from
that script's files the first time it runs.

Keep customers apart with a Headscale access policy: each organization has its own Headscale user
(`org-<tenant>`), so a policy can let each one reach Carino's support devices only. **Not set up yet**
on the Beelink.

## Giving support

The machine's page in licence.carino.systems/admin (Remote access) has everything: its RustDesk ID
and password, its support-VPN address, a **Connect with RustDesk** button and the SSH command.

**SSH**, from a workstation on the VPN that holds the CA (`~/.config/carino-support/ssh-ca`):

```bash
tools/carino-connect 100.64.0.4            # or its VPN name: carino-connect acme-meeting-room
```

`tools/carino-connect` signs a certificate for your SSH key valid for 8 hours when you have none or it
expired, then runs `ssh carino-support@MACHINE`. By hand, that is:

```bash
ssh-keygen -s ~/.config/carino-support/ssh-ca -I "$USER-$(date +%F)" -n carino-support -V +8h ~/.ssh/id_ed25519.pub
ssh carino-support@acme-meeting-room.mesh.carino.systems
```

**RustDesk:** install the RustDesk client once and point it at Carino's server (Settings › Network:
ID server and relay `rus.carino.systems`, key from `/var/srv/rustdesk/id_ed25519.pub` on the Beelink).
Then the button on the machine's page opens it (`rustdesk://connection/new/ID?password=…`) and it
connects without anyone at the screen. Or type the ID and password into RustDesk by hand.

The RustDesk ID: RustDesk 1.2 and later keep it encrypted in their settings (`enc_id`), so
the program asks RustDesk itself (its Flatpak's `rustdesk --get-id`, as the account that runs it) and keeps the
last one in `/var/lib/carino-support/rustdesk-id`. `sudo carino-support checkin --print` shows it.

The RustDesk password: every machine makes its own random one when it enters Carino mode (activating a
licence does that, after the person agreed to unattended access): 16 letters and digits, kept
root-only in `/var/lib/carino-support/state.json`, written into RustDesk's own settings
(`RustDesk.toml` of the accounts that run it, never `/etc/skel`) and sent with the daily check-in.
The server keeps it apart from the host data and never puts it in a Topo export. Leaving Carino mode
(`remote none|public|custom`, or removing the licence) takes it out of RustDesk and deletes it, and
the next check-in clears it on the server. Without Carino mode, ask the person at the screen for the
ID and one-time password RustDesk shows.

## The customer's switch

```bash
carino-support status
sudo carino-support remote none    # or: off
sudo carino-support remote carino  # or: on
sudo carino-support logs           # this boot's warnings and errors (also: Settings › Logs)
```

## Where the private keys are

Made 2026-11-23 on the Beelink, in `~/.config/carino-support/` (emperor, mode 700). Back them up in the
password manager; they are not in any repo.

| File | What | If it leaks |
|---|---|---|
| `ssh-ca` | Support CA private key. Signs support certificates. **No passphrase yet:** add one with `ssh-keygen -p -f ~/.config/carino-support/ssh-ca` | Anyone could log in as `carino-support` on every machine that can be reached. Replace `ssh-ca.pub` in `files/base/usr/share/carino-support/`, rebuild, and update every machine |
| `rustdesk-server/id_ed25519` (+ `.pub`) | RustDesk server key pair. **Copy both into `/var/srv/rustdesk/` on the Beelink before the RustDesk server first starts** (it makes its own otherwise, and the key baked into the images would not match) | Someone could run a server the clients trust. Make a new pair, update `support.conf`, `RustDesk2.toml`, rebuild |

```bash
sudo install -d /var/srv/rustdesk
sudo install -m 600 ~/.config/carino-support/rustdesk-server/id_ed25519 /var/srv/rustdesk/
sudo install -m 644 ~/.config/carino-support/rustdesk-server/id_ed25519.pub /var/srv/rustdesk/
```

## Files

| File | Layer |
|---|---|
| `files/base/usr/bin/carino-support` | base: the Carino Support program, put there by the build (`lib/carino-support.sh`, git-ignored) |
| `files/base/usr/lib/systemd/system/carino-support.service`, `carino-support-init.service` | base: the service; remote support off on first boot |
| `files/base/usr/share/carino-support/` | base: CA public key, principals, `support.conf` |
| `files/base/etc/ssh/sshd_config.d/30-carino-support.conf` | base: SSH rules above |
| `files/base/etc/sudoers.d/carino-support` | base: passwordless sudo for the support account |
| `files/base/usr/lib/sysusers.d/carino-support.conf`, `files/base/usr/lib/tmpfiles.d/carino-support.conf` | base: the account (password locked) and its home |
| `files/base/usr/lib/sysusers.d/carino-rdp.conf`, `files/base/usr/lib/tmpfiles.d/carino-rdp.conf` | base: the remote desktop account (password locked until RDP is on) and its home |
| `files/base/usr/libexec/carino-rdp` | base: xrdp for `carino-rdp` only, off at boot (POST_SCRIPT); `keys` makes the machine's own |
| `files/base/usr/lib/systemd/system/xrdp.service.d/` | base: xrdp's key and certificate made on the machine before it first starts |
| `files/base/usr/lib/systemd/system/tailscaled.service.d/` | base: no log upload |
| `files/desktop-common/etc/skel/.var/app/com.rustdesk.RustDesk/` | desktop-common: RustDesk preset for new accounts |
| `files/de/kiosk/usr/lib/tmpfiles.d/carino-kiosk.conf` | kiosk (meeting image): the same preset for the `kiosk` account |
