"""Inside tests/home/voice.sh's container: Piper says each test sentence, `carino-voice --once` decides on it.
The expected answers are research/home-voice/phrases.tsv's, with the tiles of the image (files/purposes/home)."""
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
import unicodedata
import wave

PHRASES = "/src/research/home-voice/phrases.tsv"
VOICE = "/usr/share/carino-home/models/es_MX-claude-high.onnx"
PROGRAM = "/src/files/purposes/home/usr/libexec/carino-voice"


def norm(t):
    t = unicodedata.normalize("NFKD", t.lower())
    return " ".join(re.sub(r"[^a-z0-9ñ ]", " ", "".join(c for c in t if not unicodedata.combining(c))).split())


def main():
    from piper import PiperVoice
    voice = PiperVoice.load(VOICE)
    rows = []
    for line in open(PHRASES, encoding="utf-8"):
        if line.strip() and not line.startswith("#"):
            p = line.rstrip("\n").split("\t")
            rows.append((p[0], p[1], norm(p[2]) if len(p) > 2 else ""))
    tmp = tempfile.mkdtemp()
    ok, unasked, times, wrong = 0, 0, [], []
    for i, (said, want, warg) in enumerate(rows):
        raw, wav = os.path.join(tmp, f"{i}.22k.wav"), os.path.join(tmp, f"{i}.wav")
        with wave.open(raw, "wb") as w:
            voice.synthesize_wav(said, w)
        subprocess.run(["sox", raw, "-r", "16000", "-c", "1", wav], check=True)
        t = time.monotonic()
        out = subprocess.run([sys.executable, "-I", PROGRAM, "--once", wav], capture_output=True, text=True)
        times.append(time.monotonic() - t)
        try:
            d = json.loads(out.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            print(out.stderr[-2000:], file=sys.stderr)
            sys.exit(f"carino-voice --once gave no answer for {said!r}")
        got, garg = d["action"], norm(d["argument"])
        good = got == want and (want not in ("search", "play_tile") or
                                (garg and (warg in garg or garg in warg)))
        if good:
            ok += 1
        else:
            unasked += got not in ("none", "nothing") and got != want
            wrong.append(f"  {said!r} heard {d['heard']!r}: wanted {want} {warg}, got {got} {garg} ({d['how']})")
    print(f"carino-voice --once: {ok}/{len(rows)} right; {unasked} done that nobody asked; "
          f"{statistics.median(times):.2f} s median per sentence (with loading Whisper each time)")
    print("\n".join(wrong))


if __name__ == "__main__":
    main()
