# Fedora Custom Images

**[See the images →](https://images.carino.systems/)** — what each one is for, and how to install it.

Purpose-built **atomic Fedora** images on [bootc](https://containers.github.io/bootc/).
Each image ships a complete OS — kernel, desktop, and the integration a specific kind of
work needs — as a single OCI image, with transactional updates (`bootc upgrade`) and
one-command rollback (`bootc rollback`).

Every purpose is **pinned to exactly one session**; the pin records why the combination
works, and unpinned combinations are unsupported. Only COSMIC + Hyprland is shipped as a
desktop — both sessions come from one layer and one greeter, so the integration work is
verified once and inherited by every desktop image. Two images are appliances rather than
workstations and pin `headless`: `carino-pbx` and `carino-offline` branch off `base` and
inherit no desktop stack whatsoever.

## Image catalog

| Image | Purpose | DE pin | Why the pin |
|---|---|---|---|
| `carino-general` | general | cosmic-hyprland | single supported session: COSMIC for pointer-driven use, Hyprland when tiling is wanted |
| `carino-imagenology` | imagenology | cosmic-hyprland | calibration is applied per-display with ArgyllCMS, not by the desktop |
| `carino-security` | security | cosmic-hyprland | no desktop automounter in the session, so removable evidence is never mounted on insertion |
| `carino-gaming` | gaming | cosmic-hyprland | tearing control + bakeable per-output VRR |
| `carino-music` | music | cosmic-hyprland | no file indexer; lowest overhead |
| `carino-llms` | llms | cosmic-hyprland | leanest session; least VRAM held by the desktop |
| `carino-pbx` | pbx | headless | an appliance administered over the network: the interfaces are the web UI and SSH, so a desktop would only add attack surface, RAM and packages to patch |
| `carino-offline` | offline | headless | an appliance that has to answer on the LAN's own ports before anything else on the network is up: DNS, NTP and HTTP are its interfaces and SSH is its console, so a desktop would only add attack surface, RAM and packages to patch to the one box the network cannot lose |
| `carino-meeting` | meeting | kiosk | a box with one job and no desktop to wander into: the session shows the listed apps and nothing else, and it is X11 so remote control works with nobody at the screen |
| `carino-home` | home | kiosk | a TV with one job for someone who shouldn't have to learn a computer: the session shows big tiles and the videos they open, nothing else, and it is X11 so remote support works with nobody at the screen |

The catalog is derived by scanning `config/purposes/*.conf` — there is no separate
catalog file to fall out of sync.

`carino-llms` runs **llama.cpp's `llama-server`** as its model server: router mode over
`/srv/models` (one GGUF file per model, or a folder per model), one model in memory at a
time, loaded when a request names it and unloaded after 10 idle minutes. It answers on
`http://127.0.0.1:8080`, with Llama Chat in the browser and the OpenAI-compatible API at
`/v1` (`/v1/chat/completions`, `/v1/models`); the model list follows the folder by itself.
It is upstream's Vulkan container (`ghcr.io/ggml-org/llama.cpp:server-vulkan`, a Quadlet:
`llama-server.service`), downloaded on the first start and kept current by
`podman-auto-update.timer`, because Fedora 45's `llama-cpp` package can't be installed
beside `whisper-cpp` (both ship `libggml`). Ollama is installed as an extra but not
enabled; `sudo carino-import-ollama-models` brings its models into `/srv/models`. It
has not been built or booted with llama.cpp yet.

`carino-meeting` is a **video-call and remote-support station**: it boots straight into
Zoom and RustDesk, with no desktop or launcher on screen: Start is a room panel with
one gold button to join a meeting. Both apps are
installed from Flathub on first boot (so the first boot needs a network) and updated
daily; administration is the console, SSH, or the menu's administrator terminal
(Settings › Logs, advanced), with the account created at first boot. It
builds and lints but has not been installed on hardware yet — see `SCOPE.md` §4.4.

`carino-home` is **a TV for an older person**: Start fills the screen with a large clock and
big tiles the family chose (`/etc/carino-home/tiles.conf` on the device, edited remotely by
the family or Carino), each opening a YouTube channel, playlist or search in FreeTube (no
Google account, no ads). Under them only "Ayuda" and "Apagar"; Settings is a small gear for
technicians. **"Ayuda"** (the button, or saying "ayuda") tells Carino at once: `carino-support
ask-help` sends a request for help to Carino's console, which emails Carino's staff and, when the
client has one, a family contact; the TV says and shows "Le avisé a Carino" (or that Carino
already knows, when asked again within 10 minutes). When Carino can't be told (no licence, no
network), it opens Licence and support instead, where Carino connects from. **Voice:** press "Hablar" (or the remote's talk key) and say
"súbele", "pausa", "ponme las noticias", "busca videos de mariachi", "¿qué hora es?"…: whisper.cpp
writes it down, exact phrases and then a small embedding model (IBM Granite 107M) decide which
command it is, and Piper answers in Mexican Spanish; when unsure it does nothing, and it asks
before suspending or turning off. Everything runs on the device, no internet (`carino-voice`;
why each part is what it is: `research/home-voice`). It builds and is tested under Xvfb and on
synthetic speech, but it has not been installed on a TV or heard older people's voices yet.

`carino-pbx` is Asterisk with the **FreePBX 17** web UI, MariaDB, Apache and the PHP 8.2
runtime FreePBX requires. The OS and that runtime update transactionally like every other
image; FreePBX itself is installed on first boot (it writes to `/var`, which a bootc
image cannot carry across upgrades) and updates itself with `fwconsole ma upgradeall`.
See `research/manifest-pbx.json` for what was verified and what is still untested.

`carino-offline` is an **intranet keystone appliance: authoritative and recursive DNS, LAN
time, internal-CA trust store, an RPM mirror and offline content over HTTP, and the
sneakernet media pipeline** — 18 packages around bind, chrony, Caddy and kiwix-serve, plus
the optical-media tooling a courier's disc needs. It is the box that answers names, time,
trust and packages for a LAN with no WAN. It is deliberately not a workstation: there is no
desktop, no session and no Flatpak mechanism on this branch. It is also deliberately not
the router — DHCP, routing and VLANs stay on the network's router, because a service layer is
only worth layering if one box dying does not take the network with it. What makes it an
image rather than a package list is the system integration: port 53 has to be taken away
from `systemd-resolved` by masking (it is preset-enabled on the base, so `systemctl
disable` does not survive a preset re-run), `/etc/resolv.conf` has to be re-owned in the
same breath or the appliance is left with no resolver at all, an internal CA needs a place
in the trust store where a site root actually lands, `dnf` has to be pointable at a LAN
mirror without deadlocking the box's own package tooling, and chrony has to keep serving
time with nothing upstream reachable. The plan this image serves — a whole offline site, of
which this is one box — is at <https://offline.carino.systems>. Nothing in it has been
booted; `research/manifest-offline.json` records what was verified, how, and what is
therefore still a claim.

## Quickstart

Needs a Linux host with bash and podman: see [Dependencies per platform](#dependencies-per-platform).

```bash
./build.sh list                          # catalog: image, DE, description, pin reason
./build.sh generate all                  # emit Containerfiles (chain-aware)
./build.sh build gaming                  # build one image (bare purpose or full name)
./build.sh build all --push              # build everything; push the published images
./build.sh iso carino-gaming   # installer ISO → output/IMAGE/install.iso ('all' for every image)
./build.sh iso home --lang es-MX  # installs in Spanish (Mexico) → output/carino-home-es-MX/install.iso
```

An ISO made with `--lang es-MX` installs the machine in Spanish (Mexico): language, Latin American keyboard
and Mexico City time. The image is the same; the language is the machine's, and its updates keep it. A
machine already installed changes with `sudo localectl set-locale LANG=es_MX.UTF-8` (every image carries
Spanish and English).

**A test VM on demand**, in the Beelink's Cockpit (vm.carino.systems › Virtual machines), from any branch,
without publishing anything:

```bash
~/Git/git-tools/ci run Custom-Images vm.yml [branch] image=home lang=es-MX
```

The image runner builds the image and hands it to the Beelink (carino/beelink `services/testvm`), which makes its
installer ISO, the same a real machine gets, and a VM `carino-test-home-es-MX` that installs from it (replacing
the previous one of that name; at most 2 test VMs). Its first boot asks for the account.

Already on a Fedora bootc/Atomic install? Adopt an image in place — no reinstall:

```bash
sudo bootc switch <ref>      # registry refs coming soon; ISO is only for bare-metal first installs
```

## Dependencies per platform

Images are built on Linux only: macOS and Windows are not build hosts. `bootc` is not needed on the
build host either: it runs inside each build (`bootc container lint`) and on the installed machines.

| | Build the images | Installer ISOs | Kiosk tests (`tests/kiosk/run.sh`) |
|---|---|---|---|
| **Linux** | bash 4+, rootless podman, tens of GB free for container storage (the `llms` layer alone is 8–9 GB); `make` optional. Pulls `quay.io/fedora/fedora-bootc:45` | the built image, plus `sudo` for rootful, privileged podman. Pulls `quay.io/centos-bootc/bootc-image-builder` | podman, Python 3 and a built `carino-meeting` (`./build.sh build meeting`). Pulls `docker.io/koalaman/shellcheck` |
| **macOS** | not a build host | not a build host | not run here |
| **Windows** | not a build host | not a build host | not run here |

`tools/check-drift.sh` wants a SimpleSetup checkout beside this one (`../SimpleSetup`, or
`CARINO_SETUP`). `tools/carino-connect` runs on a Linux support workstation with the OpenSSH client,
on the support VPN.

```
# Fedora Workstation (Atomic and bootc hosts have podman already: run build.sh on the host, not in a toolbox)
sudo dnf install podman make python3 git-core
# Debian / Ubuntu
sudo apt install podman make python3 git
```

## Documentation

- **[Website](docs/index.html)** — catalog, how it works, get started, FAQ (GitHub Pages ready from `docs/`)
- **[ARCHITECTURE.md](ARCHITECTURE.md)** — binding spec for the build flow
- **[SCOPE.md](SCOPE.md)** — project scope, research findings, open decisions
- **[SimpleSetup](https://github.com/MiguelCarino/SimpleSetup)** — companion project: post-install setup for other distros and DEs

## Licensing

**Mine — GNU Affero General Public License v3.0 or later.** The build tooling
(`build.sh`, `lib/`), the layer and purpose configuration (`config/`), the files
baked into the images (`files/`), the generated Containerfiles, `tools/` and the
website under `docs/`. Copyright © 2026 Miguel Carino. Full terms in
[LICENSE](LICENSE).

**Not mine.** This project's licence does not cover, and could not cover, the
following. Each keeps its own terms.

| Path / artefact | What it is | Licence | Notice |
| --- | --- | --- | --- |
| [`docs/fonts/`](docs/fonts/) | IBM Plex Sans, IBM Plex Mono, Red Hat Display | SIL OFL 1.1 | [`docs/fonts/OFL.txt`](docs/fonts/OFL.txt) |
| **The images this tooling builds** | Fedora bootc base + the packages each purpose installs | Per package — Fedora's licences, incl. GPL-family | [LICENSING.md](LICENSING.md) |

An image *built* by this tooling is not a derived work of it: it is an
aggregation of Fedora packages with a few configuration files. Building one for
yourself triggers no obligation at all.

**Publishing an ISO or pushing an image to a registry is distribution**, and the
GPL-family components inside the images — Asterisk and FreePBX in `carino-pbx`,
ArgyllCMS in `carino-imagenology`, kiwix-tools in `carino-offline`, plus MariaDB,
httpd and PHP — carry source
obligations that become yours at that moment. This is satisfiable the ordinary
way, and [LICENSING.md](LICENSING.md) sets out how, along with the one trap to
avoid: install Fedora's stock packages and Fedora remains the distributor of
their source; rebuild or patch a package and you do not.

**Read [LICENSING.md](LICENSING.md) before your first public release.**
