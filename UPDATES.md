# How the appliances update

```
images.yml (Forgejo, the Beelink's image runner) ── build, sign, push ──> registry.carino.systems
                                                                                 │  licensed machines only
appliance: carino-update.timer (weekly) ── bootc upgrade ──────────────────────────┘
           staged; applied as the machine shuts down or restarts (never a restart by itself)
```

1. **Build:** `.forgejo/workflows/images.yml` runs on a push to `main`, every Saturday, or by hand
   (`git/ci run Custom-Images images.yml`).
   - It runs on the Beelink's image runner (label `bootc`, registered to this repo only), which keeps the
     layers between runs.
   - Each image is built and pushed on its own (`./build.sh build <image> --push`), so one that fails doesn't
     hold the others back.
2. **Publish:** `build.sh` pushes each image as `:latest` and `:<fedora>-<yyyymmdd>`, signed with sigstore.
   - The key is the runner's: `SIGN_KEY` and `SIGN_PASSPHRASE_FILE`, from `/etc/beelink/images-sign/` on the
     Beelink.
   - It refuses to push anywhere but `localhost` unsigned.
   - The Beelink keeps `:latest` and the last 4 dated tags.
3. **Who may download:** the registry answers only machines whose licence gives support (active, or in its
   grace period).
   - Carino Support writes the machine's login, its device id and token, into `/etc/ostree/auth.json`
     (carino-support's `registry.go`).
   - An ended licence stops getting updates; the machine keeps working.
4. **Only Carino's images:** the base layer's `carino-image-trust` writes `/etc/containers/policy.json`, which
   requires Carino's signature for anything from registry.carino.systems.
   - The public key is `files/base/usr/share/pki/containers/carino-images.pub`.
   - The signatures' location is in `/etc/containers/registries.d/carino.yaml`.
   - An unsigned image, or one signed with another key, is refused.
5. **On the machine:** `carino-update.timer` runs weekly (catching up at boot if the machine was off) and calls
   `bootc upgrade`, which downloads and stages the new image.
   - ostree switches to it at the next shutdown or restart. The previous image stays available
     (`bootc rollback`).
   - Flatpaks update in place.
   - `carino-llms`: its llama.cpp server container (`llama-server.service`) updates in place every day
     (`podman-auto-update.timer`), and goes back to the previous one if the new one doesn't start.
   - `carino-update status` shows the last check.
6. **The ISOs** (`./build.sh iso`) point the installed system at `registry.carino.systems/carino-<image>:latest`
   (the ISO's install switches to the image it was made from).
   - Machines installed from the first ISOs followed `localhost/carino-<image>`, where no update arrives.
     Carino Support switches them to the registry once.

**The signing key is never replaced.** Every appliance trusts only it, so a new key would need a new image on
every machine, installed by hand. It is backed up with `/etc/beelink`.

**Not covered yet:**
- Machines that never shut down (pbx, offline) apply a staged update only when someone restarts them.
- The ISOs are made by hand: bootc-image-builder needs `--privileged`, which the runner can't give.
