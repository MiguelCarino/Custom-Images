# Remote support

Every image ships the same way in for Carino support, all self-hosted and open source:

| Piece | In which images | What it does |
|---|---|---|
| **SSH certificates** | all (base) | The `carino-support` account logs in only with a short-lived certificate signed by Carino's support CA. It has passwordless sudo. |
| **Support VPN** | all (base) | Fedora's open-source `tailscale` client for Carino's Headscale (`vpn.carino.systems`). Off until it is joined at handover. No logs go to Tailscale's servers. |
| **RustDesk** | images with a screen (desktop-common) | Flatpak, preset to `rus.carino.systems` and its public key. Someone at the screen accepts each session. |

Topo needs nothing on the machines: its monitor checks that they answer (ping, TCP, HTTP...).

The image holds **public values only** (`/usr/share/carino-support/`): the support CA's public key, the
VPN address, RustDesk's server and public key. No password or private key is shared between machines,
so one machine (or one leaked file) never opens the others.

## SSH rules on every image

`/etc/ssh/sshd_config.d/30-carino-support.conf`:

- Root can't log in over SSH.
- Passwords work **from the local network only** (10/8, 172.16/12, 192.168/16, link-local, ULA). From anywhere
  else, the support VPN included, it takes a key in `~/.ssh/authorized_keys` or a support certificate.
- A certificate from the support CA logs in **only as `carino-support`**: only that account has a
  principals file (`/usr/share/carino-support/principals/`), so the CA can't be used to log in as the
  customer's own accounts.

## Licence keys

A customer turns Carino support on by typing a licence key, like a Red Hat activation key. No
technical knowledge needed: on a kiosk, **Windows key › Licence › Activate**; anywhere,
`sudo carino-support activate KEY`.

| Key | Made with (on the Beelink) | On the machine |
|---|---|---|
| `CARI-XXXX-XXXX-XXXX-XXXX` | `sudo /usr/libexec/beelink/beelink-licence new --org "Acme Clinic" --seats 3` | Activates online at `vpn.carino.systems/activate`: the Beelink checks the key, counts the seat and answers with the organization's name and a 15-minute one-time VPN key for the organization's own Headscale user. The machine joins the VPN and switches to remote mode `carino`. |
| `CISO-XXXX-XXXX-XXXX-XXXX` | `… new --org "Acme Clinic" --isolated` | For isolated organizations with no connection: checked on the machine only (pattern and check character) and shown as **Isolated Supported Organization**. Nothing connects anywhere. |

The last character catches typos offline. Four characters inside are a tag made with the Beelink's
secret (`/etc/beelink/licence-secret`): `beelink-licence verify KEY` tells a key Carino made from a
made-up one. The machine can't check the tag (it has no secret), so an isolated key is only a label,
not protection. `beelink-licence list` shows keys and seats used, `revoke KEY` stops new activations.

Technicians can still join a machine by hand with a raw Headscale key:
`sudo headscale preauthkeys create -u <user id> -e 1h`, then `sudo carino-support join <key> <name>`.

## Remote modes (the customer's choice)

| Mode | `sudo carino-support remote …` | Menu (Windows key › Support) |
|---|---|---|
| `carino` | Carino supports the machine: RustDesk via `rus.carino.systems`, support account and VPN on | Carino Systems supports this device |
| `public` | No Carino: RustDesk uses RustDesk's public servers; support account and VPN off | No Carino: public servers |
| `custom HOST KEY` | No Carino: RustDesk uses the customer's own server | No Carino: our own server |
| `none` | No remote support: everything off, and the kiosk keeps RustDesk closed | No remote support at all |

`carino-support off` / `on` are short for `remote none` / `remote carino`. The mode is rewritten into
every account's RustDesk settings (only the server lines; the rest is kept) and RustDesk restarts.
State: `/var/lib/carino-support/mode` and `licence`.

Keep customers apart with a Headscale access policy: each organization has its own Headscale user
(`org-<name>`), so a policy can let each one reach Carino's support devices only, never another
organization's machines. **Not set up yet** on the Beelink.

## Giving support

Sign a certificate for your own SSH key, valid for a few hours (the CA's private key stays on the
machine that signs, see below):

```bash
ssh-keygen -s ~/.config/carino-support/ssh-ca -I "$USER-$(date +%F)" -n carino-support -V +8h ~/.ssh/id_ed25519.pub
ssh carino-support@acme-meeting-room.mesh.carino.systems
```

RustDesk: ask the person at the screen for the ID and one-time password RustDesk shows. Unattended access
is off as shipped. Turn it on only when the customer agrees, with a different password per machine
(RustDesk › Settings › Security › permanent password).

## The customer's switch

```bash
carino-support status
sudo carino-support remote none    # or: off
sudo carino-support remote carino  # or: on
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
| `files/base/usr/bin/carino-support` | base: the customer's switch and `join` |
| `files/base/usr/share/carino-support/` | base: CA public key, principals, `support.conf` |
| `files/base/etc/ssh/sshd_config.d/30-carino-support.conf` | base: SSH rules above |
| `files/base/etc/sudoers.d/carino-support` | base: passwordless sudo for the support account |
| `files/base/usr/lib/sysusers.d/carino-support.conf`, `files/base/usr/lib/tmpfiles.d/carino-support.conf` | base: the account (password locked) and its home |
| `files/base/usr/lib/systemd/system/tailscaled.service.d/` | base: no log upload |
| `files/desktop-common/etc/skel/.var/app/com.rustdesk.RustDesk/` | desktop-common: RustDesk preset for new accounts |
| `files/de/kiosk/usr/lib/tmpfiles.d/carino-kiosk.conf` | kiosk (meeting image): the same preset for the `kiosk` account |
