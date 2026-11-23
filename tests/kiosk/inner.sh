#!/usr/bin/env bash
# Runs inside the test container (tests/kiosk/run.sh): puts this tree's files over the image, then
# runs the unit tests and, with GUI=1, the screenshot walk.
set -uo pipefail
for layer in base desktop-common de/kiosk; do
  cp -a "/src/files/$layer/." /
done
chmod 0440 /etc/sudoers.d/* 2>/dev/null
systemd-sysusers >/dev/null 2>&1
id kiosk >/dev/null 2>&1 || useradd -m -d /var/home/kiosk kiosk
fail=0
python3 -I /src/tests/kiosk/unit.py -v || fail=1
if [[ ${GUI:-1} == 1 ]]; then
  dnf -q -y install xorg-x11-server-Xvfb xdotool xwd ImageMagick feh >/dev/null 2>&1 || true
  export XDG_RUNTIME_DIR=/tmp/rt HOME=/tmp/home
  mkdir -p "$XDG_RUNTIME_DIR" "$HOME"; chmod 700 "$XDG_RUNTIME_DIR"
  Xvfb :5 -screen 0 1280x900x24 >/dev/null 2>&1 &
  sleep 2
  export DISPLAY=:5
  openbox --config-file /usr/share/carino-kiosk/openbox-rc.xml >/dev/null 2>&1 &
  sleep 1
  /usr/libexec/carino-wallpaper >/dev/null 2>&1
  for lang in en_US es_MX; do
    LANG=$lang.UTF-8 python3 -I /src/tests/kiosk/gui.py "/out/$lang" || fail=1
  done
  rm -f /out/sheet-*.png
  for lang in en_US es_MX; do
    magick montage "/out/$lang"/*.png -tile 4x -geometry 480x338+6+6 -background '#0b0905' \
      "/out/sheet-$lang.png" 2>/dev/null
  done
fi
exit $fail
