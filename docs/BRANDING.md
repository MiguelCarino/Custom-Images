# Branding and Fedora's trademarks

## What the images show

- **Boot:** Plymouth theme `carino` (`files/base/usr/share/plymouth/themes/carino/`): the gold C and
  "CARINO SYSTEMS" on black, with Fedora's spinner animation below (plain artwork from
  `plymouth-theme-spinner`, copied in at build time). `carino-boot-splash` makes it the default and
  rebuilds the initramfs; the base layer adds the `rhgb quiet` kernel arguments.
- **Kiosk menu › Licence:** the notice Fedora asks for (below).
- **Wallpapers:** the ten designs of Branding's `wallpapers/` (`make_wallpapers.py`), in every image
  with a screen (desktop-common, `/usr/share/backgrounds/carino/<W>x<H>/`): 3840x2160 (16:9),
  1920x1200 (16:10), 2560x1080 (21:9) and 1080x1920 (portrait), about 75 MB. The kiosk shows one behind
  its apps (`carino-wallpaper`, with `feh`), from the canvas closest to the screen's shape, redrawn when a
  screen changes, and changes design by itself every 30 minutes. Settings › Display picks a design or a
  plain background and how often it changes (never, 5 or 15 or 30 minutes, an hour, a day). To refresh
  them, re-render in Branding and copy those four `out/` folders over these.
- **Window frames and pop-ups (kiosk):** the openbox theme `Carino`
  (`files/de/kiosk/usr/share/themes/Carino/openbox-3/themerc`, Red Hat Display titles): near-black
  frames with a gold border and title, the same for Alt+Tab. The menu's own dialogs are frameless cards
  with the mark, a gold edge (red for an error), a gold title and the main button in gold; the
  first-boot notice is `carino-notice` (mark, title, spinner) instead of a grey `xmessage`.
- **Kiosk menu, room panel:** flat and square, Red Hat Display in large light weights, gold only for
  what matters most (the main button, the chosen item). A meeting room has one job, so Start has one
  button: the place on top (`KIND` in `menu.conf`, "Meeting room", and the licence's site), the
  device's state as icons at the top right (network, speaker, microphone, remote support; amber when
  something is wrong, each opening its Settings page), a large clock and date, the kiosk's main app as
  the gold button ("Join or start a meeting"), a line under it that says in words what isn't ready
  ("Ready for a meeting" when nothing is), "Open now" with a button per app window on screen (it
  brings that window to the front), and a row of small buttons below: the other apps, Get help
  (Licence and support, with the RustDesk ID), Browser, Settings and Power (one popup: Log out,
  Suspend, Restart, Shut down). Nothing is hidden behind an edge swipe, and Settings keeps its menu on
  the left with a large back button. Start shows the current wallpaper, darkened, behind it all. The
  device's name is its hostname; Settings › About (advanced) gives it a name of any text (the pretty
  hostname), shown with the hostname in brackets: "Boardroom (meeting-room-1)". Replaced the tile style
  (Metro) on 2026-11-27.
- **Carino Home's tiles (kiosk, `START=tiles` in `menu.conf`):** Start keeps the place, the state icons
  and the clock (smaller), and shows the family's tiles three to a row instead of the main button: each a
  dark panel with a gold bottom edge, a gold play mark and its name in 34px type, filling with gold under
  the pointer or the remote's focus. Below them only Help and Turn off; Settings becomes a small gear by
  the state icons. Start shows itself at login (`SHOW_AT_START=yes`). With voice (Carino Home), "Speak"
  ("Hablar") comes first under the tiles, gold.
- **Voice panel (Carino Home, `carino-voice`):** a band at the bottom of the screen, above everything, with
  a gold top edge, the microphone in gold, what it is doing in 30px ("Te escucho…", "Pongo Noticias") and
  what it heard in 22px under it; it closes by itself a few seconds after.
- **Administrator's terminal (kiosk):** Settings › Logs › Show advanced settings › Open a terminal:
  an `xterm` in the menu's colours that starts on `su -l` as the administrator (the first-boot
  account in `wheel`), so nothing runs until their password is typed, and closing su closes it.
- **Quick panel (kiosk):** during a call (a Zoom meeting window) the Windows key opens a strip at the
  right edge instead of Start, so the call stays in view: volume, microphone and sound mute, network,
  Start, and Leave the call (closes the call's window; the app asks leave or end).
- **Glance (kiosk):** after `GLANCE_AFTER` idle minutes (`menu.conf`, 10; 0 never), never during a
  call or over the menu, the room shows the wallpaper with its name, a large clock, the date and the
  device's state in words (`carino-menu --glance`, started by the session; idle time from `xssstate`).
  Any touch or key closes it and opens Start.
- **Motion (kiosk menu):** tiles and power buttons rise in, icons grow under the pointer, buttons fade
  between states, advanced settings slide open, dialogs fade in, and the network status pulses while
  there is no internet. GTK draws all of it; nothing needs a compositor.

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

## Testing the kiosk

`tests/kiosk/run.sh` lints every script in `files/` and `tests/` (ShellCheck), checks the Python
programs parse, then, in a throwaway container from the built meeting image with this tree's files
copied over it, runs the unit tests (`tests/kiosk/unit.py`: translations, sound outputs, network
status, hardware, check-in, licence keys, the RustDesk password, logs, wallpapers, theme) and walks
every Start and Settings page (also licensed, with a RustDesk ID), the quick panel, the dialogs, the
notice and Glance in English and Spanish, saving screenshots
and contact sheets to `tests/kiosk/out/`. `--no-gui` skips the screenshots. Under the test's Xvfb a
GTK program's second window paints black, so the dialogs are each drawn by their own program there
(`tests/kiosk/dialog.py`).
