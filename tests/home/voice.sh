#!/usr/bin/env bash
# tests/home/voice.sh — Carino Home's voice, the program itself (files/purposes/home/usr/libexec/carino-voice), on the
# 50 test sentences of research/home-voice spoken by Piper: each goes through `carino-voice --once` (Whisper, the
# rules, the embedding model behind Fedora's own llama-server) in a Fedora 45 container with Home's packages, on 4
# CPU cores. Prints right, wrong, and actions done that nobody asked for. Synthetic speech: it tests the chain and its
# speed, not older people's voices in a living room (research/home-voice/README.md: recordings).
#
#   tests/home/voice.sh MODELS_DIR    a folder with Home's models (what carino-home-models downloads)
#
# Needs podman. Downloads nothing but Fedora's packages.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
MODELS=${1:?usage: tests/home/voice.sh MODELS_DIR}
MODELS=$(cd "$MODELS" && pwd)
TAG=localhost/carino-home-voice-test

podman build -q -t "$TAG" -f - "$ROOT" >/dev/null <<'EOF'
FROM registry.fedoraproject.org/fedora:45
RUN dnf -y install python3-pywhispercpp python3-piper-tts llama-cpp sox python3-gobject gtk3 && dnf clean all
EOF

podman run --rm --cpus 4 --security-opt label=disable -v "$ROOT":/src:ro -v "$MODELS":/models:ro "$TAG" bash -c '
set -euo pipefail
mkdir -p /usr/share/carino-home
cp -a /src/files/purposes/home/usr/share/carino-home/. /usr/share/carino-home/
ln -s /models /usr/share/carino-home/models
llama-server --model /models/granite-embedding-107m-multilingual-Q8_0.gguf --embeddings --host 127.0.0.1 \
  --port 8093 --threads 2 --ctx-size 512 >/tmp/embed.log 2>&1 &
for _ in $(seq 60); do curl -sf http://127.0.0.1:8093/health >/dev/null && break; sleep 1; done
CARINO_MENU=/src/files/de/kiosk/usr/bin/carino-menu python3 -I /src/tests/home/voice_check.py
'
