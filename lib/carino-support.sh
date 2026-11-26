#!/usr/bin/env bash
# lib/carino-support.sh — puts the Carino Support program into the base layer's files
# (files/base/usr/bin/carino-support, git-ignored) before the images are built. Sourced by build.sh and
# tests/kiosk/run.sh.
#
# Carino Support (Carino's own repo carino/carino-support, closed source) is the licence, remote support,
# support VPN, monitoring and backup on every machine Carino supports; on the appliances the kiosk's Carino
# menu runs its commands. Where the program comes from, first match wins:
#
#   CARINO_SUPPORT_BIN=/path/to/carino-support   a program built already (linux, this machine's architecture)
#   CARINO_SUPPORT_SRC=/path/to/carino-support   a checkout, built here in golang:1.25 with podman
#                                                (the version: its `git describe`)
#   otherwise                                    the release CARINO_SUPPORT_VERSION (config/build.conf) from
#                                                Carino's Forgejo, checked against the release's
#                                                SHA256SUMS-programs. The repo is private: the token is
#                                                FORGEJO_TOKEN, or ~/.config/forgejo/token.
#
# FORGEJO_URL (default https://git.carino.systems) is where the release is.

CARINO_SUPPORT_DEST="${SCRIPT_DIR:-.}/files/base/usr/bin/carino-support"

_cs_arch() {
  case "$(uname -m)" in
    x86_64) echo x86_64 ;;
    aarch64|arm64) echo arm64 ;;
    *) die "carino-support: no build for $(uname -m)" ;;
  esac
}

# stage_carino_support: files/base/usr/bin/carino-support, from one of the sources above.
stage_carino_support() {
  local dest=$CARINO_SUPPORT_DEST tmp
  tmp="$(mktemp -d)"
  if [[ -n ${CARINO_SUPPORT_BIN:-} ]]; then
    [[ -f $CARINO_SUPPORT_BIN ]] || die "CARINO_SUPPORT_BIN: no file $CARINO_SUPPORT_BIN"
    cp "$CARINO_SUPPORT_BIN" "$tmp/carino-support"
  elif [[ -n ${CARINO_SUPPORT_SRC:-} ]]; then
    local src v goarch
    src="$(cd "$CARINO_SUPPORT_SRC" && pwd)" || die "CARINO_SUPPORT_SRC: no folder $CARINO_SUPPORT_SRC"
    [[ -f $src/go.mod ]] || die "CARINO_SUPPORT_SRC: $src is not the carino-support repo"
    v="$(git -C "$src" describe --tags --dirty 2>/dev/null || echo 0.0.0-dev)"
    v=${v#v}
    goarch=amd64; [[ $(_cs_arch) == arm64 ]] && goarch=arm64
    info "carino-support $v: building from $src"
    podman run --rm --security-opt label=disable -v "$src:/src:ro" -v "$tmp:/out" -w /src \
      -v carino-support-go-cache:/root/.cache -v carino-support-go-mod:/go/pkg/mod \
      -e CGO_ENABLED=0 -e GOOS=linux -e GOARCH="$goarch" -e GOFLAGS=-buildvcs=false \
      docker.io/library/golang:1.25 \
      go build -trimpath -ldflags "-s -w -X main.version=$v" -o /out/carino-support . \
      || die "carino-support: the build failed"
  else
    local v=${CARINO_SUPPORT_VERSION:-} url=${FORGEJO_URL:-https://git.carino.systems} token name sum
    [[ -n $v ]] || die "carino-support: set CARINO_SUPPORT_VERSION (config/build.conf), CARINO_SUPPORT_SRC or CARINO_SUPPORT_BIN"
    token=${FORGEJO_TOKEN:-}
    [[ -n $token || ! -r $HOME/.config/forgejo/token ]] || token="$(<"$HOME/.config/forgejo/token")"
    [[ -n $token ]] || die "carino-support: the release needs a Forgejo token (FORGEJO_TOKEN or ~/.config/forgejo/token)"
    name="carino-support-$v-linux-$(_cs_arch)"
    info "carino-support $v: the release's $name"
    local -a get=(curl -sSfL --retry 2 -H "Authorization: token $token")
    "${get[@]}" -o "$tmp/SHA256SUMS" "$url/carino/carino-support/releases/download/v$v/SHA256SUMS-programs" \
      || die "carino-support: no release v$v at $url (is it tagged and built?)"
    sum="$(awk -v n="$name" '$2 == n || $2 == "*" n { print $1 }' "$tmp/SHA256SUMS")"
    [[ -n $sum ]] || die "carino-support: $name is not in the release's SHA256SUMS-programs"
    "${get[@]}" -o "$tmp/carino-support" "$url/carino/carino-support/releases/download/v$v/$name" \
      || die "carino-support: couldn't download $name"
    echo "$sum  $tmp/carino-support" | sha256sum -c --quiet - || die "carino-support: $name doesn't match its checksum"
  fi
  chmod 0755 "$tmp/carino-support"
  "$tmp/carino-support" version >/dev/null 2>&1 || die "carino-support: the program doesn't run on this machine"
  mkdir -p "$(dirname "$dest")"
  mv "$tmp/carino-support" "$dest"
  rm -rf "$tmp"
  info "$("$dest" version) → files/base/usr/bin/carino-support"
}
