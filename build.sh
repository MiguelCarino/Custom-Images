#!/usr/bin/env bash
# build.sh — THE entry point for the fedora-custom-images build flow.
#
# CLI (ARCHITECTURE.md §5):
#   ./build.sh list                          # catalog: image, DE, description, pin reason
#   ./build.sh generate [IMAGE|all]          # emit Containerfiles (chain-aware)
#   ./build.sh build    [IMAGE|all] [--push] # generate + podman build in dependency order
#   ./build.sh iso      IMAGE|all [--lang L] # bootc-image-builder → output/IMAGE/install.iso
#   ./build.sh iso-config [--lang L]         # only the ISO's installer config → generated/iso-firstboot.toml
#   ./build.sh blueprint [IMAGE|all]         # emit osbuild blueprint TOML (experimental)
#   ./build.sh clean                         # rm -rf generated/
#
# Global flags (before or after the subcommand): --registry R  --tag T  --no-cache
# IMAGE accepts the full name (carino-gaming) or the bare
# purpose (gaming).

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

# shellcheck source=lib/common.sh
source "${SCRIPT_DIR}/lib/common.sh"
# shellcheck source=lib/generate.sh
source "${SCRIPT_DIR}/lib/generate.sh"
# shellcheck source=lib/blueprint.sh
source "${SCRIPT_DIR}/lib/blueprint.sh"
# shellcheck source=lib/carino-support.sh
source "${SCRIPT_DIR}/lib/carino-support.sh"

# ---------------------------------------------------------------------------
# Usage
# ---------------------------------------------------------------------------

usage() {
  cat <<'EOF'
Usage: ./build.sh COMMAND [ARGS] [FLAGS]

Commands:
  list                          Show the image catalog (image, DE, description, pin reason)
  generate  [IMAGE|all]         Emit Containerfiles for the image's layer chain (default: all)
  build     [IMAGE|all] [--push]
                                Generate + podman build in dependency order; --push
                                publishes the final images (never carino-layer-* intermediates)
                                as :TAG and :<fedora>-<date>, signed with SIGN_KEY and
                                SIGN_PASSPHRASE_FILE (required for any registry but localhost)
  iso       IMAGE|all [--lang L]
                                Build installer ISOs via bootc-image-builder
                                into output/<image>/install.iso (needs sudo + built images);
                                --lang es-MX installs Spanish (Mexico): language, Latin
                                American keyboard, Mexico City time (ISO_LANG, config/build.conf)
  iso-config [--lang L]         Write only the installer config an ISO gets (first-boot account,
                                language) to generated/iso-firstboot.toml; prints its path
  blueprint [IMAGE|all]         Emit an osbuild blueprint TOML (experimental, default: all)
  clean                         Remove the generated/ directory

Flags (accepted before or after the command):
  --registry R                  Override REGISTRY from config/build.conf
  --tag T                       Override TAG from config/build.conf
  --no-cache                    Pass --no-cache to podman build
  -h, --help                    Show this help

IMAGE is a full image name (carino-gaming) or a bare purpose (gaming).
EOF
}

# ---------------------------------------------------------------------------
# Argument parsing — flags may appear anywhere relative to the subcommand.
# ---------------------------------------------------------------------------

PUSH=0
NO_CACHE=0
LANG_GIVEN=0
POSITIONAL=()

while (($#)); do
  case "$1" in
    --registry)
      [[ $# -ge 2 ]] || die "--registry requires a value"
      REGISTRY="$2"; shift 2 ;;
    --tag)
      [[ $# -ge 2 ]] || die "--tag requires a value"
      TAG="$2"; shift 2 ;;
    --lang)
      [[ $# -ge 2 ]] || die "--lang requires a value (es-MX)"
      ISO_LANG="$2"; LANG_GIVEN=1; shift 2 ;;
    --no-cache)
      NO_CACHE=1; shift ;;
    --push)
      PUSH=1; shift ;;
    -h|--help)
      usage; exit 0 ;;
    -*)
      die "unknown flag '$1' (see ./build.sh --help)" ;;
    *)
      POSITIONAL+=("$1"); shift ;;
  esac
done

COMMAND="${POSITIONAL[0]:-}"
TARGET="${POSITIONAL[1]:-}"
[[ ${#POSITIONAL[@]} -le 2 ]] \
  || die "too many arguments: '${POSITIONAL[*]}' (see ./build.sh --help)"

if [[ -z "$COMMAND" ]]; then
  usage >&2
  exit 1
fi

if (( PUSH )) && [[ "$COMMAND" != build ]]; then
  die "--push is only valid with the 'build' command"
fi
if (( LANG_GIVEN )) && [[ "$COMMAND" != iso && "$COMMAND" != iso-config ]]; then
  die "--lang is only valid with the 'iso' and 'iso-config' commands (the language is the installed machine's, not the image's)"
fi

# REGISTRY/TAG assignments above act as environment overrides here (§6).
load_build_conf

# ---------------------------------------------------------------------------
# Target helpers
# ---------------------------------------------------------------------------

# resolve_targets — $1 = IMAGE | all | "" -> purpose ids, one per line.
# An empty target means "all". Unknown images die with the valid list.
resolve_targets() {
  local t="${1:-all}"
  if [[ "$t" == all ]]; then
    list_purposes
  else
    resolve_image "$t"
  fi
}

# build_order — $* = purpose ids -> every layer needed, one per line, in
# topological order (root-first) with each shared layer listed exactly once.
# Chains are root-first, so first-seen order across chains is already valid.
build_order() {
  local p layer chain seen=" "
  for p in "$@"; do
    # `|| return 1`, not a bare assignment: build_order is itself called from
    # inside a command substitution, and bash ignores -e in there, so a
    # layer_chain die() would otherwise be swallowed twice over — once by the
    # `for layer in $(...)` this replaced, and once by the disabled -e.
    chain="$(layer_chain "$p")" || return 1
    # shellcheck disable=SC2086 # layer ids never contain whitespace
    for layer in $chain; do
      if [[ "$seen" != *" ${layer} "* ]]; then
        seen+="${layer} "
        echo "$layer"
      fi
    done
  done
}

# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

cmd_list() {
  local p name purposes
  printf '%-30s %-16s %s\n' "IMAGE" "DE" "DESCRIPTION"
  printf '%-30s %-16s %s\n' "-----" "--" "-----------"
  # Plain assignment so list_purposes' die() propagates under set -e
  # (a `for p in $(...)` substitution would swallow the failure).
  purposes="$(list_purposes)"
  for p in $purposes; do
    name="$(image_name "$p")"           # subshell — does not clobber conf vars
    load_layer_conf "purpose:$p"
    printf '%-30s %-16s %s\n' "$name" "$DE" "$DESCRIPTION"
    printf '%-30s %-16s pin: %s\n' "" "" "$PIN_REASON"
  done
}

cmd_generate() {
  local p targets
  # Plain assignment so resolve_targets' die() propagates under set -e
  # (a `for p in $(...)` substitution would swallow the failure).
  targets="$(resolve_targets "$TARGET")"
  for p in $targets; do
    generate_image "$p"
  done
}

cmd_build() {
  local -a purposes=()
  local p layer ref out ctx targets layers
  # Plain assignment so resolve_targets' die() propagates under set -e
  # (`mapfile < <(...)` would discard the process substitution's status).
  targets="$(resolve_targets "$TARGET")"
  mapfile -t purposes <<<"$targets"
  [[ -n "$targets" && ${#purposes[@]} -gt 0 ]] || die "no targets resolved"

  # ---- Build every needed layer once, in dependency order ----------------
  # Plain assignment so build_order's die() propagates under set -e
  # (a `for layer in $(...)` substitution would swallow the failure).
  layers="$(build_order "${purposes[@]}")"
  # The base layer carries the Carino Support program (lib/carino-support.sh).
  if grep -qx base <<<"$layers"; then
    stage_carino_support
  fi
  for layer in $layers; do
    emit_layer_containerfile "$layer"
    ref="$(layer_image_ref "$layer")"
    out="$(layer_output_name "$layer")"
    ctx="$(layer_context_dir "$layer")"

    local -a args=(build -f "${GENERATED_DIR}/${out}/Containerfile" -t "$ref")
    if (( NO_CACHE )); then
      args+=(--no-cache)
    fi
    info "building ${ref}  (layer: ${layer})"
    podman "${args[@]}" "$ctx"
  done

  # ---- Push only the published images, never the intermediates -----------
  if (( PUSH )); then
    for p in "${purposes[@]}"; do
      push_image "$(layer_image_ref "purpose:$p")"
    done
  fi
}

# push_image — $1 = a built image's ref. Pushes it as it is (:TAG) and as <FEDORA_VERSION>-<yyyymmdd> (UTC), so an
# earlier build can be switched back to; the Beelink's monthly prune keeps the newest dated tags. Signed with
# sigstore when SIGN_KEY (private key) and SIGN_PASSPHRASE_FILE are set: the appliances' policy.json
# (carino-image-trust) refuses registry.carino.systems images without Carino's signature, so a push anywhere but
# localhost without them is refused here first.
push_image() {
  local ref="$1" dated
  dated="${ref%:*}:${FEDORA_VERSION}-$(date -u +%Y%m%d)"
  local -a sign=()
  if [[ -n ${SIGN_KEY:-} ]]; then
    [[ -r $SIGN_KEY && -r ${SIGN_PASSPHRASE_FILE:-} ]] \
      || die "SIGN_KEY ($SIGN_KEY) and SIGN_PASSPHRASE_FILE (${SIGN_PASSPHRASE_FILE:-unset}) must be readable"
    sign=(--sign-by-sigstore-private-key "$SIGN_KEY" --sign-passphrase-file "$SIGN_PASSPHRASE_FILE")
  elif [[ $REGISTRY != localhost ]]; then
    die "pushing to ${REGISTRY} needs SIGN_KEY and SIGN_PASSPHRASE_FILE: its images must be signed"
  fi
  info "pushing ${ref} and ${dated##*/}${sign[*]:+ (signed)}"
  podman push "${sign[@]}" "$ref"
  podman push "${sign[@]}" "$ref" "docker://${dated}"
}

# iso_lang_kickstart — ISO_LANG -> the kickstart lines that set the installed machine's language, keyboard
# and time zone (nothing when empty). Anaconda writes them to /etc on the installed machine, where bootc's
# updates keep them: the image itself is the same for every language.
iso_lang_kickstart() {
  case "${ISO_LANG:-}" in
    "") ;;
    es-MX)
      printf '%s\n' 'lang es_MX.UTF-8' \
        "keyboard --vckeymap=latam --xlayouts='latam'" \
        'timezone America/Mexico_City --utc' ;;
    *) die "ISO_LANG/--lang: no language '${ISO_LANG}' (es-MX, or empty for the installer's defaults)" ;;
  esac
}

# write_firstboot_config — the installer config for FIRSTBOOT=interactive images, with no config/iso.toml:
# 'firstboot --enable' and ISO_LANG's lines -> generated/iso-firstboot.toml, its path on stdout. Also what
# the Beelink's test VMs install with (./build.sh iso-config, Custom-Images' vm.yml).
write_firstboot_config() {
  local gen_cfg="${GENERATED_DIR}/iso-firstboot.toml" lang_ks
  lang_ks="$(iso_lang_kickstart)"
  mkdir -p "${GENERATED_DIR}"
  printf '[customizations.installer.kickstart]\ncontents = """\nfirstboot --enable\n%s"""\n' \
    "${lang_ks:+${lang_ks}$'\n'}" > "$gen_cfg"
  printf '%s\n' "$gen_cfg"
}

# _iso_one — $1 = purpose id -> installer ISO at output/<image>/install.iso (output/<image>-<lang>/ with
# ISO_LANG, so a Spanish ISO never stands where the English one was expected).
_iso_one() {
  local p="$1" name ref out_dir
  name="$(image_name "$p")${ISO_LANG:+-${ISO_LANG}}"
  ref="$(layer_image_ref "purpose:$p")"
  out_dir="${REPO_ROOT}/output/${name}"

  # bootc-image-builder reads root's container storage, but build.sh builds
  # rootless — sync the image across when root's copy is missing or stale.
  local uid rid
  uid="$(podman image inspect --format '{{.Id}}' "$ref" 2>/dev/null || true)"
  rid="$(sudo podman image inspect --format '{{.Id}}' "$ref" 2>/dev/null || true)"
  # Not built here: the published image, the one the machines will update to (licensed reads come through nginx;
  # this host reads without a login)
  if [[ -z "$uid" && -z "$rid" && $REGISTRY != localhost ]]; then
    info "pulling the published ${ref} into root container storage"
    sudo podman pull -q "$ref" >/dev/null || die "couldn't pull ${ref} — or build it here: ./build.sh build $p"
    rid="$(sudo podman image inspect --format '{{.Id}}' "$ref" 2>/dev/null || true)"
  fi
  [[ -n "$uid" || -n "$rid" ]] \
    || die "image ${ref} not found locally — run: ./build.sh build $p"
  if [[ -n "$uid" && "$uid" != "$rid" ]]; then
    info "copying ${ref} into root container storage (needed by bootc-image-builder)"
    podman save "$ref" | sudo podman load
  fi

  # User accounts — the bootc base images ship none and the unattended
  # installer creates none. FIRSTBOOT=interactive images prompt on first boot;
  # otherwise config/iso.toml credentials are the only way in.
  local -a cfg_mount=() cfg_flag=()
  local lang_ks
  lang_ks="$(iso_lang_kickstart)"
  # bootc-image-builder takes kickstart lines or users from config/iso.toml, not both: the language is set
  # through the kickstart, so with an iso.toml it couldn't be.
  if [[ -n "$lang_ks" && -f "${CONFIG_DIR}/iso.toml" ]]; then
    die "ISO_LANG=${ISO_LANG} needs the first-boot account (no config/iso.toml): move config/iso.toml aside, or leave ISO_LANG empty and set the language after installing (localectl set-locale)"
  fi
  if [[ -f "${CONFIG_DIR}/iso.toml" ]]; then
    cfg_mount=(-v "${CONFIG_DIR}/iso.toml:/config.toml:ro")
    cfg_flag=(--config /config.toml)
    info "using config/iso.toml (users etc.)"
  elif [[ "${FIRSTBOOT:-interactive}" == "interactive" ]]; then
    # Anaconda disables initial-setup by default on kickstart installs, which
    # would silently undo the enablement baked into the image — the kickstart
    # must say firstboot --enable for the first-boot prompt to survive.
    local gen_cfg
    gen_cfg="$(write_firstboot_config)"
    cfg_mount=(-v "${gen_cfg}:/config.toml:ro")
    cfg_flag=(--config /config.toml)
    info "no config/iso.toml — injecting 'firstboot --enable'; first boot prompts for the initial user"
    [[ -z "$lang_ks" ]] || info "installs in ${ISO_LANG}: $(tr '\n' ';' <<<"$lang_ks")"
  else
    warn "no config/iso.toml and FIRSTBOOT=none — the installed system will have NO user accounts;"
    warn "copy config/iso.toml.example to config/iso.toml and set a user first."
  fi

  # Installed machines follow ref for their updates (bootc upgrade): the ISO's install switches to the image it was
  # made from (bootc-image-builder has no --target-imgref any more), so on localhost no update ever arrives.
  [[ $REGISTRY != localhost ]] \
    || warn "REGISTRY=localhost: machines installed from this ISO will never get an update"
  mkdir -p "$out_dir"
  # The previous ISO goes first: if this build or the move below fails, no older ISO is left at the
  # path looking like the new one (2026-11-28: a device was installed from a 4-day-old ISO that way).
  if [[ -f "${out_dir}/install.iso" ]]; then
    rm -f "${out_dir}/install.iso"
    info "removed the previous output/${name}/install.iso"
  fi
  info "building ISO for ${ref} → output/${name}/install.iso (privileged, needs sudo)"
  sudo podman run --privileged --rm \
    -v "${out_dir}:/output" \
    -v /var/lib/containers/storage:/var/lib/containers/storage \
    "${cfg_mount[@]}" \
    quay.io/centos-bootc/bootc-image-builder:latest \
    --type iso --rootfs "${ROOTFS:-ext4}" "${cfg_flag[@]}" --local "$ref"

  # bootc-image-builder emits bootiso/install.iso; surface it at the §5 path.
  # The builder ran as root, so the move and ownership fix need sudo too.
  if [[ -f "${out_dir}/bootiso/install.iso" ]]; then
    sudo mv -f "${out_dir}/bootiso/install.iso" "${out_dir}/install.iso"
    sudo chown "$(id -u):$(id -g)" "${out_dir}/install.iso"
    info "ISO ready: output/${name}/install.iso"
  else
    warn "expected ${out_dir}/bootiso/install.iso not found — check builder output above"
  fi
}

cmd_iso() {
  [[ -n "$TARGET" ]] \
    || die "iso requires an IMAGE argument or 'all' (see ./build.sh list)"
  local p targets
  # Plain assignment so resolve_targets' die() propagates under set -e.
  targets="$(resolve_targets "$TARGET")"
  iso_lang_kickstart >/dev/null   # an unknown language stops here, before any sudo
  for p in $targets; do
    _iso_one "$p"
  done
}

cmd_blueprint() {
  local p targets
  # Plain assignment so resolve_targets' die() propagates under set -e.
  targets="$(resolve_targets "$TARGET")"
  for p in $targets; do
    emit_blueprint "$p"
  done
}

# iso-config [--lang L]: only the installer config an ISO gets (first-boot account, language), without building
# one; its path on stdout. The Beelink's test VMs (vm.yml) make their ISO from it.
cmd_iso_config() {
  [[ -z "$TARGET" ]] || die "iso-config takes no image: the config is the same for every one"
  write_firstboot_config
}

cmd_clean() {
  rm -rf "${GENERATED_DIR}"
  info "removed ${GENERATED_DIR#"${REPO_ROOT}"/}/"
}

# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

case "$COMMAND" in
  list)      cmd_list ;;
  generate)  cmd_generate ;;
  build)     cmd_build ;;
  iso)       cmd_iso ;;
  iso-config) cmd_iso_config ;;
  blueprint) cmd_blueprint ;;
  clean)     cmd_clean ;;
  *)
    die "unknown command '$COMMAND' (valid: list generate build iso iso-config blueprint clean)" ;;
esac
