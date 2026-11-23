# Branding and Fedora's trademarks

## What the images show

- **Boot:** Plymouth theme `carino` (`files/base/usr/share/plymouth/themes/carino/`): the gold C and
  "CARINO SYSTEMS" on `#14110a`, with Fedora's spinner animation below (plain artwork from
  `plymouth-theme-spinner`, copied in at build time). `carino-boot-splash` makes it the default and
  rebuilds the initramfs; the base layer adds the `rhgb quiet` kernel arguments.
- **Kiosk menu › Licence:** the notice Fedora asks for (below).
- **Wallpapers:** the ten designs of Branding's `wallpapers/` (`make_wallpapers.py`), in every image
  with a screen (desktop-common, `/usr/share/backgrounds/carino/`): `landscape/` at 3840x2160 and
  `portrait/` at 1080x1920, about 50 MB. The kiosk shows one behind its apps (`carino-wallpaper`, with
  `feh`; Sharp gold by default, portrait on a screen taller than wide, redrawn when a screen changes)
  and Settings › Display picks another or a plain background. To refresh them, re-render in Branding
  and copy `out/3840x2160/` and `out/1080x1920/` over these folders.

The logo PNG is rendered from Branding's `marks/carino.svg` with the Red Hat Display font (the
brand's display face, OFL). To change it, edit the SVG in this doc's history (commit "Carino boot
splash…") and render with `rsvg-convert`.

## Why there is no Fedora logo

Fedora's trademark guidelines (docs.fedoraproject.org/en-US/legal/trademarks/, read 2026-11-23):

- **Modified Fedora can't use the Fedora logo.** Only *unmodified* Fedora may, for pre-loaded systems
  and appliances, and an appliance may carry no non-Fedora software. These images add packages,
  files and settings, so they are modified Fedora.
- **Modified Fedora may use the "Fedora Remix" name and logo**, if the company's own brand is more
  prominent and a prominent statement says the user is getting modified Fedora and where to get
  the real one. Combining Fedora marks with other words or designs is not allowed, so a joined
  "Carino + Fedora" logo isn't an option either.
- **Without permission, never** imply that Fedora or Red Hat endorses, supports or is responsible
  for the product, and never use "Fedora" in a product or company name.

Chosen (2026-11-23): Carino's marks only, no Fedora Remix badge.

## Fedora's name and logos are replaced

The guidelines ask a remix that's distributed to remove `fedora-logos`, `fedora-release` and
`fedora-release-notes`, or replace them with packages of its own without Fedora's marks.
`carino-release` (base layer, build time) does that:

- swaps `fedora-release` for Fedora's own unbranded `generic-release`, and `fedora-logos` for
  `generic-logos`. They provide what other packages need (`system-release(45)` for dnf, the dist
  macros, `system-logos` for Plymouth), so updates and dnf work as before;
- writes `/usr/lib/os-release` as **Carino Images 45** (`ID=carino`, `ID_LIKE=fedora`,
  `VERSION_ID=45`). `bootc-image-builder` falls back to `ID_LIKE` when it doesn't know `ID`, so
  ISOs still build from Fedora 45's recipe. Boot entries, the login console and `hostnamectl`
  show the new name.

Still needed outside the images: the "not provided or supported by the Fedora Project, official
Fedora at https://fedoraproject.org/" notice on the website and in the paperwork that comes with
a machine. Images without the kiosk menu show it nowhere yet.

The installer on an ISO is Fedora's own Anaconda, built by `bootc-image-builder` from Fedora's
packages, so it may still name Fedora while installing. That is unmodified Fedora software.

This is a reading of the guidelines, not legal advice. For anything unclear, the Fedora Council
answers trademark questions (legal@lists.fedoraproject.org).
