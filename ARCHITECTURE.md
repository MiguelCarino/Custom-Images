# Architecture — Build Flow Specification

Status: **binding spec** for the v1 build flow. Package manifests are deliberately
minimal starter sets; the full package/environment phase comes after the flow works.

---

## 1. Concept

Every image is a **chain of bootc layers**, each layer an OCI image built `FROM` its
parent:

```
quay.io/fedora/fedora-bootc:45               (upstream)
  └─ base                                    hardening, common CLI tools, first-boot account
       ├─ desktop-common                     DE-agnostic desktop infrastructure
       │    ├─ de/cosmic-hyprland            COSMIC + Hyprland sessions
       │    │    └─ <purpose>                the published image
       │    └─ de/kiosk                      X11 autologin, only the apps a purpose lists
       │         └─ <purpose>                the published image
       └─ de/headless                        console + SSH, no desktop at all
            └─ <purpose>                     the published image
```

Each **purpose is pinned to exactly one DE** (a hard requirement — the pin encodes why
the combination works; unpinned combinations are unsupported). `headless` is a value of
that field like any other: the pin still answers "which session does this purpose run
in", and for an appliance the answer is "none — the console". A headless layer parents
directly to `base`, so nothing on that branch inherits PipeWire, portals, Flatpak, fonts
or Mesa. The published image name is:

```
carino-<purpose>              e.g.  carino-gaming
```

Intermediate layer images are named `carino-layer-<layer-id>` and are build
infrastructure, not published artifacts.

## 2. Image catalog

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

`carino-meeting` pins `kiosk`, a session layer on `desktop-common` that is not a desktop:
lightdm logs the passwordless `kiosk` account into an X11 session whose only program is
`/usr/libexec/carino-kiosk-session`. That script keeps the Flatpak apps listed under
`/usr/share/carino-kiosk/apps.d/*.list` on screen (one `<app id> <window class text>` per
line). The layer ships the session; the purpose ships the list and names the same ids in
`FLATPAKS` so §8 installs them. The reasoning is in `SCOPE.md` §4.4.

Only COSMIC + Hyprland is shipped as a desktop: both sessions come from one layer and one
greeter, so the integration work is verified once and inherited by all six desktop
images. `DE` remains a required field so adding a second desktop later stays a one-line
change per purpose.

`carino-pbx` and `carino-offline` are the appliances, and they are what the field was
already able to express. Neither is a workstation; both pin `DE="headless"` — a layer under
`config/layers/de/` whose `PARENT` is `base` rather than `desktop-common`. Nothing in the
build system needed changing for either: a purpose's parent has always been derived from
its pin, and a layer's parent has always come from its own conf. `headless` was written for
`pbx` but was never specific to it, which is what adding a second consumer demonstrated —
the branch took a new purpose with no code change and no layer change.

The catalog is **derived** by scanning `config/purposes/*.conf` — there is no separate
catalog file to fall out of sync.

## 3. Repository layout

```
├── build.sh                    # THE entry point (list | generate | build | iso | blueprint | clean)
├── Makefile                    # thin convenience wrapper over build.sh
├── lib/
│   └── common.sh               # shared functions (see §6)
├── tools/
│   ├── check-drift.sh          # purpose drift vs Carino Setup (see §11b)
│   └── purpose-apps/<purpose>.apps
├── config/
│   ├── build.conf              # global defaults: FEDORA_VERSION, REGISTRY, TAG, BASE_IMAGE
│   ├── layers/
│   │   ├── base.conf
│   │   ├── desktop-common.conf
│   │   └── de/
│   │       ├── cosmic-hyprland.conf
│   │       ├── headless.conf   # the "no desktop" session; its PARENT is base
│   │       └── kiosk.conf      # locked X11 session; its PARENT is desktop-common
│   └── purposes/
│       ├── general.conf        # each declares DE="<pin>"
│       ├── imagenology.conf
│       ├── security.conf
│       ├── gaming.conf
│       ├── music.conf
│       ├── llms.conf
│       ├── pbx.conf            # DE="headless"
│       ├── offline.conf        # DE="headless"
│       └── meeting.conf        # DE="kiosk"
├── files/                      # static files COPYed into layers, mirrored by layer id
│   ├── base/                   #   layer dirs are created on demand; only desktop-common,
│   │                           #   purposes/pbx and purposes/offline exist today. A dir
│   ├── desktop-common/         #   maps to / — base/etc/… → /etc/…
│   ├── de/cosmic-hyprland/
│   └── purposes/<purpose>/
├── generated/                  # emitted Containerfiles + blueprints (gitignored)
│   └── <image-or-layer>/Containerfile
├── output/                     # ISOs (gitignored)
├── docs/                       # static website (GitHub Pages ready)
│   └── index.html
├── research/                   # repo-verified package research (input for the package phase)
├── legacy/                     # the pre-restructure system, kept for reference
├── ARCHITECTURE.md             # this file
└── SCOPE.md
```

## 4. Config file format

Plain bash, sourced. Every value optional unless marked required.

### Layer conf (`config/layers/**.conf`)

```bash
LAYER="desktop-common"          # required, unique id; de layers use "de/<name>"
DESCRIPTION="one line"          # required
PARENT="base"                   # required; layer id, or "" for the root layer
                                # (root layer builds FROM ${BASE_IMAGE})
PACKAGES="pkg1 pkg2 @group"     # dnf install set; @groups allowed
COPRS="owner/project ..."       # COPRs enabled before install (left enabled)
REPO_RPMS="https://…rpm ..."    # repo-definition RPMs (Remi, RPM Fusion) installed
                                #   before COPRs and PACKAGES, for third-party repos
                                #   that are not COPRs; may use ${FEDORA_VERSION}
SERVICES_ENABLE="a.service ..." # systemctl enable
SERVICES_MASK="b.service ..."   # systemctl mask (how purposes silence inherited daemons)
KARGS="karg1 karg2"             # kernel args (see §7)
FLATPAKS="org.app.Id ..."       # installed on first boot, NOT at build time (see §8)
POST_SCRIPT="post.sh"           # optional, relative to files dir; runs as final RUN
```

### Purpose conf (`config/purposes/*.conf`)

Same fields, plus:

```bash
PURPOSE="gaming"                # required; must match filename
DE="cosmic-hyprland"            # required; must match a config/layers/de/<DE>.conf
                                #   ("headless" is such a layer — see §2)
PIN_REASON="one line"           # required; why this DE
```

`LAYER`/`PARENT` are **not** set in purpose confs — the parent is always the pinned DE
layer, derived. Files dir is `files/purposes/<PURPOSE>/`.

## 5. `build.sh` CLI

```
./build.sh list                          # catalog: image, DE, description, pin reason
./build.sh generate [IMAGE|all]          # emit Containerfiles (chain-aware)
./build.sh build    [IMAGE|all] [--push] # generate + podman build in dependency order
./build.sh iso      IMAGE|all [--lang L] # bootc-image-builder → output/IMAGE/install.iso
./build.sh blueprint [IMAGE|all]         # emit osbuild blueprint TOML (experimental)
./build.sh clean                         # rm -rf generated/
```

Global flags (before or after the subcommand): `--registry R` `--tag T` `--no-cache`.
Defaults from `config/build.conf`. `IMAGE` accepts the full name
(`carino-gaming`) or the bare purpose (`gaming`).

Behavior requirements:
- `set -euo pipefail` everywhere; helpful errors (unknown image lists valid ones).
- `build all` builds each layer **once** in topological order (base → desktop-common →
  each needed DE → purposes); shared layers are never rebuilt per-purpose within a run.
- `--push` pushes only the published images, not `carino-layer-*` intermediates.
- `iso` runs bootc-image-builder via `sudo podman run --privileged --rm
  -v ./output:/output -v /var/lib/containers/storage:/var/lib/containers/storage
  quay.io/centos-bootc/bootc-image-builder:latest --type iso --rootfs <ROOTFS>
  --local <image-ref>` — fedora-bootc declares no default root filesystem type,
  so `ROOTFS` (config/build.conf, default ext4) is always passed. If
  `config/iso.toml` exists (copy of `config/iso.toml.example`, gitignored) it is
  passed as `--config` — the unattended installer creates no accounts itself.
  With `FIRSTBOOT=interactive` (config/build.conf default) the images ship
  Fedora initial-setup, which prompts for the first user on the console at
  first boot, so `config/iso.toml` is optional — but Anaconda disables
  initial-setup by default on kickstart installs, so when no iso.toml is given
  `iso` injects a `firstboot --enable` kickstart fragment via a generated
  config. With `FIRSTBOOT=none` a missing iso.toml means an
  uninstallable-into system and `iso` warns accordingly.
- `iso --lang es-MX` (or `ISO_LANG=es-MX`, config/build.conf) adds `lang es_MX.UTF-8`, `keyboard latam` and
  `timezone America/Mexico_City` to that kickstart fragment and writes `output/IMAGE-es-MX/install.iso`. The
  language belongs to the installed machine (Anaconda writes it to `/etc`, which bootc's updates keep), never to
  the image, which is the same for every language and carries Spanish and English (`glibc-langpack-es`/`-en`,
  base layer). bootc-image-builder takes a kickstart or `config/iso.toml`'s users, not both, so `--lang` with an
  iso.toml stops with an error. `--lang` on any other command is an error.
  The builder reads **root's** container storage while `build` runs rootless, so
  `iso` first syncs the image into root storage (`podman save | sudo podman load`)
  whenever root's copy is missing or its image ID differs from the rootless one.

## 6. `lib/common.sh` interface (binding for all scripts)

```bash
info(), warn(), die()                    # logging; die exits 1
load_build_conf()                        # sources config/build.conf, applies env overrides
list_purposes()                          # -> purpose ids, one per line (from config/purposes/)
resolve_image()                          # $1 purpose-or-image-name -> echoes purpose id, dies if unknown
image_name()                             # $1 purpose id -> fedora-<purpose>-<de>
layer_chain()                            # $1 purpose id -> ordered layer ids root-first,
                                         #   e.g. "base desktop-common de/cosmic-hyprland purpose:general"
layer_slug()                             # $1 layer id -> filesystem/image-name-safe form
                                         #   e.g. de/cosmic-hyprland -> de-cosmic-hyprland
layer_image_ref()                        # $1 layer id -> full image ref for FROM/-t
load_layer_conf()                        # $1 layer id or purpose:<id> -> sources the conf,
                                         #   normalizes vars, sets FILES_DIR
```

## 7. Kernel arguments

Emitted as `/usr/lib/bootc/kargs.d/<slot>-<name>.toml` containing `kargs = [...]`.
Slots are **assigned by layer kind** so two layers can never collide:

| Slot | Layer kind |
|---|---|
| 10 | base |
| 20 | desktop-common |
| 30 | DE layers |
| 40 | purpose layers |

## 8. Flatpaks — first boot, never build time

`RUN flatpak install` inside a container build is unreliable (no session bus, no
network guarantees). Instead:

- The generator writes each layer's `FLATPAKS` to
  `/usr/share/fedora-images/flatpaks.d/<slot>-<name>.list` (one app id per line).
- `desktop-common` ships (via its `files/` dir) a oneshot
  `flatpak-setup.service` + script: on first boot with network, add Flathub and install
  every id under `flatpaks.d/`, then stamp `/var/lib/fedora-images/.flatpaks-done`.

The installer lives in `desktop-common`, so **the headless branch has no Flatpak
mechanism at all** — a purpose pinned to `headless` must deliver everything as RPMs or
install it itself. Both purposes on that branch live with this, in opposite directions.
`carino-pbx` installs FreePBX itself, with a first-boot oneshot (`freepbx-setup.service`)
and for the underlying reason that governs the whole branch: on bootc the image's `/var` is
copied into the machine once at install and never refreshed by `bootc upgrade`, so anything
that lives in `/var` cannot be baked at build time and still be updatable. `carino-offline`
takes the other route — everything it ships is an RPM or a unit in its own files tree, and
it sets no `FLATPAKS` line at all, deliberately rather than by oversight: a Flatpak listed
there would be written to a list nothing on the machine ever reads. It still owns the
`/var` rule, from the other side: nothing it adds is baked into its `/var`, and
`/usr/lib/tmpfiles.d/carino-offline.conf` creates the mirror, content and ZIM directories
empty at boot instead, so the data outlives every upgrade and rollback and a reinstall
loses it. What `bind` and `caddy`'s own RPMs put there is empty directories and symlinks —
`bind` recreates its `/var/named` tree at every boot from `/usr/lib/tmpfiles.d/named.conf`,
and `caddy` ships no such file, so the purpose's own tmpfiles entry recreates
`/var/lib/caddy` for it.

## 9. Generated Containerfile shape

One per layer, `generated/<layer-or-image-name>/Containerfile`:

```
# header comment: generated-by, layer, chain position, regen command
FROM <parent ref>
LABEL org.opencontainers.image.title=... description=...
# Repo RPMs (if any):    RUN rpm -i --nodeps --nosignature https://…/x-release.rpm
# COPRs (if any):        RUN dnf -y copr enable ...
# Packages (if any):     RUN dnf -y install ... && dnf clean all
# Files (if files dir):  COPY files-root/ /      (build context trick, see below)
# Services:              RUN systemctl enable ...  / systemctl mask ...
# Kargs:                 written via COPY or heredoc into /usr/lib/bootc/kargs.d/
# Flatpak list:          written into /usr/share/fedora-images/flatpaks.d/
# Post script:           RUN /tmp/post.sh (copied, run, removed)
# Final line:            RUN bootc container lint
```

**Build context rule (fixes the legacy bug):** every layer builds with its **own
files dir as context** — `podman build -f generated/<x>/Containerfile files/<x>/`
(or an empty stub context when the layer has no files). `COPY` paths are always
context-relative; `../../` escapes are forbidden.

## 10. osbuild blueprint emitter (experimental)

`build.sh blueprint IMAGE` flattens the image's full chain (packages, services, kargs)
into a single osbuild blueprint TOML at `generated/<image>/blueprint.toml` — the
traditional-Workstation backend. Marked experimental; ISO production for this backend is
a later phase, so the blueprint is currently an **export**, not a build path: hand it to
`composer-cli` yourself.

A blueprint is a **lossy** copy of the image, never an equivalent. Everything it cannot
carry is reported twice — in the TOML header and as a `warn` on the terminal — so a
thinner blueprint is never mistaken for a clean generate:

| Mechanism | Blueprint behaviour |
|---|---|
| `COPRS` | listed as unresolved; the repo must be configured host-side or the depsolve fails |
| `REPO_RPMS` | same as `COPRS` — a blueprint cannot install a repo-definition RPM either |
| `FLATPAKS` | dropped (first-boot mechanism, §8) |
| `FILES_DIR` static files | dropped — the classic image will not contain them |
| `POST_SCRIPT` | dropped |
| `SERVICES_ENABLE` naming a unit that only ships in `FILES_DIR` | **omitted** from `enabled` |

That last row is a correctness requirement, not a preference: osbuild runs
`systemctl enable` during the build, and a missing unit fails the whole build. Emitting
the enable would produce a blueprint that cannot build at all, so the name is omitted and
listed in the header for re-adding once the unit is provisioned host-side. Units that
come from packages (`gdm.service`, `tuned.service`, `podman-auto-update.timer`, …) are unaffected —
only units the layer mirrors in itself are omitted. A Quadlet (`*.container` under
`/usr/share/containers/systemd/`, such as `llms`' `llama-server.container`) is a static file like any
other: it is never listed in `SERVICES_ENABLE` (systemd generates its unit at boot, so there is nothing to
`systemctl enable` at build time; its own `[Install]` section enables it), and a blueprint drops it.

## 11. Starter package sets (this phase only)

Purpose and layer confs ship a **small starter set** (roughly 5–15 packages) drawn only
from names already verified in `research/manifest-*.json`. Full manifests, integration
files, udev rules, PipeWire configs etc. land in the package phase. Two integration
examples are wired now to prove the mechanisms end to end:

- `gaming`: `KARGS="split_lock_detect=off"`
- `music`: `KARGS="threadirqs"` and `SERVICES_MASK="power-profiles-daemon.service"`

**Both appliances are exempt, deliberately.** `pbx` ships ~40 packages, a `REPO_RPMS` line
and nine static files; `offline` ships 18 packages and twelve static files, one of which
is its `POST_SCRIPT`.
The starter-set rule exists because a workstation's package list is a starting point its
user builds on, so shipping a guess costs nothing to correct. An appliance has no such
user: its package list *is* the product. A PBX missing its database or its PHP runtime is
not a smaller PBX, it is a broken one, and a keystone that cannot sign a zone or verify a
disc is not a smaller keystone. Both sets are fully researched and verified rather than
provisional — `research/manifest-pbx.json` and `research/manifest-offline.json`.

## 11b. Purpose drift check (against Carino Setup)

Several purposes exist in both this project and [Carino Setup](https://setup.carino.systems/),
which configures an already-installed system across ~40 distros plus Windows and macOS. The
two deliver the same purpose by deliberately different means — Setup reaches for Flatpak
wherever a package name is not portable, this project puts things in `/usr` as RPMs — so
comparing package names would flag correct decisions as errors.

`tools/check-drift.sh PURPOSE` compares at the **application** level instead, against an
explicit manifest in `tools/purpose-apps/<purpose>.apps`. "Medical Imaging includes a DICOM
viewer" is a fact about the purpose; "it arrives as `io.github.nroduit.Weasis`" is a fact
about the delivery target. Only the first is shared.

| Report | Meaning |
|---|---|
| `MISSING` | an app the manifest marks `both`, present on one side only |
| `UNEXPECTED` | an app declared one-sided that has turned up on the other side |
| `UNMAPPED` | a package or flatpak either project ships that no manifest row claims |

`UNMAPPED` is what stops the manifest going stale: adding a package to either side without
recording it in the manifest is itself a violation. Each manifest row carries the token each
side *would* use even when that side does not ship it yet, so a row flips to clean the moment
the gap is closed rather than reporting forever.

Setup lives outside this repo; point `CARINO_SETUP` at it, or leave it beside this checkout
as `../SimpleSetup`. If it is not found the check **skips loudly and exits 2** — a comparison
that could not run must never read as a pass. Default output is a report (exit 0); `--strict`
exits non-zero, which is how it should be wired once the package phase in §11 lands.

Neither appliance will ever have one: the check compares this project against Carino Setup,
and Setup has no PBX profile and no intranet-server profile — a purpose that exists on one
side only has nothing to drift from. That is a fact about the boundary in SCOPE.md §2, not
a gap to close. `offline` needs one caveat the others do not: Carino Setup's purpose menu
also lists an item called *Offline* (SCOPE.md §11). What that item installs was not
inspected here, so the two are treated as a name collision rather than a shared purpose; if
a manifest is ever written for `offline`, establish first that the names mean the same
thing, because a drift report between an appliance and a workstation profile would be noise
in both directions.

Only `imagenology` has a manifest today. Weasis ships as a first-boot flatpak (§8), so its
row is clean; the check still reports three missing viewers (Aliza MS, InVesalius,
xmedcon). That is scheduled §11 work, not an oversight, and it is left as a visible
violation on purpose.

## 11c. Reference check

`tools/check-refs.sh` validates that the repo's cross-references still resolve. Docs and code
point at each other constantly — `ARCHITECTURE.md` §10, `config/purposes/`, the §6 interface —
and those references rot silently: a renamed image or a resectioned spec leaves prose that
still reads fine and is simply wrong.

| Report | Meaning |
|---|---|
| `SECTION` | `DOC.md` §N where DOC.md defines no section N |
| `SELF` | a bare §N inside a `.md` that the same file does not define |
| `PATH` | a repo-relative path named in prose that does not exist |
| `IFACE` | §6's documented interface vs the functions `lib/common.sh` defines, both directions |

`legacy/` and `generated/` are excluded — the first is a frozen archive whose references
describe the world as it was, the second is regenerated output. Default output is a report
(exit 0); `--strict` exits non-zero. Run with `make refs`.

## 12. Update model (what users get)

- Installed systems track their image: `bootc upgrade` (staged, applied on reboot),
  `bootc switch <ref>` to move between purposes, `bootc rollback` to revert.
- Any existing Fedora bootc/Atomic install can adopt an image with `bootc switch` —
  the ISO is only for bare-metal first installs.
```
