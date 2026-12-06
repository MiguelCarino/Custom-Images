"""The whole chain on synthetic speech: e2e_test.py MODELS_DIR EMBED_MODEL WHISPER_MODEL...
Piper reads each of the 50 sentences aloud (the es_MX "claude" voice), Whisper writes it down, and the text goes
through the rules and the embedding model (embed_test.classify; llama-server --embeddings on 127.0.0.1:18081).
A synthetic voice is clearer than an older person's in a living room: this measures speed and the chain itself,
not real-world accuracy (README: recordings)."""
import os
import statistics
import subprocess
import sys
import tempfile
import time
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import commands as C  # noqa: E402
import embed_test as E  # noqa: E402
from run_test import load, right  # noqa: E402

THRESHOLD, MARGIN = 0.55, 0.03
# What Whisper is told to expect (its initial prompt): the command words and the tiles' names, so a short
# command is heard as one ("pausa", not "Lausa"). Built from the command list, not from the test sentences.
PROMPT = ("Control de la tele: súbele, bájale, silencio, pausa, espérate, síguele, el que sigue, siguiente, "
          "inicio, menú, ponme, busca, qué hora es, ayuda, apaga la tele, ponlo a dormir. Secciones: "
          + ", ".join(C.TILES) + ".")


def speak(voice, text, path):
    """Piper's voice to a 16 kHz mono WAV (what Whisper takes)."""
    raw = path + ".22k.wav"
    with wave.open(raw, "wb") as w:
        voice.synthesize_wav(text, w)
    subprocess.run(["sox", raw, "-r", "16000", "-c", "1", path], check=True)
    os.remove(raw)


def main(models_dir, embed_model, whisper_models):
    from piper import PiperVoice
    from pywhispercpp.model import Model

    rows = load()
    ex_rows = E.examples()
    ex_vecs = E.embed([t for _a, t in ex_rows], embed_model)
    voice = PiperVoice.load(os.path.join(models_dir, "es_MX-claude-high.onnx"))
    tmp = tempfile.mkdtemp()
    wavs, tts = [], []
    for i, (said, _w, _a) in enumerate(rows):
        p = os.path.join(tmp, f"{i:02d}.wav")
        t = time.monotonic()
        speak(voice, said, p)
        tts.append(time.monotonic() - t)
        wavs.append(p)
    print(f"Piper: {statistics.median(tts):.2f} s per sentence (median)")
    for wm in whisper_models:
        model = Model(os.path.join(models_dir, wm), n_threads=4, print_progress=False, print_realtime=False)
        ok, unasked, stt, total, wrong = 0, 0, [], [], []
        for (said, want, warg), p in zip(rows, wavs):
            t = time.monotonic()
            heard = " ".join(s.text for s in model.transcribe(p, language="es", initial_prompt=PROMPT)).strip()
            stt.append(time.monotonic() - t)
            hit = C.by_rule(heard)
            if hit:
                got, garg = hit
            else:
                got, _score = E.classify(E.embed([heard], embed_model)[0], ex_vecs, ex_rows, THRESHOLD, MARGIN)
                garg = ""
                if got == "watch":
                    got, garg = E.watch_target(heard)
            total.append(time.monotonic() - t)
            if right(want, warg, got, garg):
                ok += 1
            else:
                unasked += got != "none" and want != got
                wrong.append(f"    {said!r} heard {heard!r}: wanted {want} {warg}, got {got} {garg}")
        print(f"\n{wm}: {ok}/{len(rows)} right; {unasked} not asked; Whisper {statistics.median(stt):.2f} s median, "
              f"{max(stt):.2f} s at most; heard to action {statistics.median(total):.2f} s median")
        print("\n".join(wrong))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
