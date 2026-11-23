# Branding and Fedora's trademarks

## What the images show

- **Boot:** Plymouth theme `carino` (`files/base/usr/share/plymouth/themes/carino/`): the gold C and
  "CARINO SYSTEMS" on `#14110a`, with Fedora's spinner animation below (plain artwork from
  `plymouth-theme-spinner`, copied in at build time). `carino-boot-splash` makes it the default and
  rebuilds the initramfs; the base layer adds the `rhgb quiet` kernel arguments.
- **Kiosk menu › Licence:** the notice Fedora asks for (below).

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

## Still to do before selling

The guidelines ask a remix that's distributed to:

1. **Remove `fedora-logos`, `fedora-release` and `fedora-release-notes`**, or replace them with
   packages of your own without Fedora's marks. `fedora-logos` isn't in these images, but
   `fedora-release-common` is, and it sets `/usr/lib/os-release` (`NAME="Fedora Linux"`). Replacing it
   is not done yet: `bootc-image-builder` picks its build recipe from `ID`/`VERSION_ID` in
   os-release, so the replacement must keep those working. Test an ISO build when doing it.
2. **Show a notice** that the software isn't provided or supported by the Fedora Project and that
   official Fedora is at https://fedoraproject.org/. Done in the kiosk menu's Licence page; still
   needed on the website and in the paperwork that comes with a machine, and on images without the
   kiosk menu.

This is a reading of the guidelines, not legal advice. For anything unclear, the Fedora Council
answers trademark questions (legal@lists.fedoraproject.org).
