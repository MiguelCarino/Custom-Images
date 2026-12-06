"""The 50 phrases by meaning: python3 embed_test.py MODEL... (embedding llama-server on 127.0.0.1:18081).
Rules first (commands.by_rule); the rest is compared with the example sentences (examples.tsv): the closest one's
action wins when it is close enough (a threshold), else nothing is done. For 'watch', the tile or the topic is read
from the sentence. Prints, per threshold: right, and actions done that nobody asked for."""
import json
import math
import os
import re
import statistics
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import commands as C  # noqa: E402
from run_test import load, right  # noqa: E402

URL = "http://127.0.0.1:18081"


def clean(text):
    """What is compared: lower case, no punctuation (Whisper writes "¡Bájale!" and "Está muy fuerte."), accents kept."""
    return " ".join(re.sub(r"[^\w ]", " ", text.lower()).split())


def embed(texts, model):
    texts = [clean(t) for t in texts]
    if "e5" in model.lower():   # multilingual-e5 was trained with this prefix on what it compares
        texts = ["query: " + t for t in texts]
    body = {"model": model, "input": texts}
    req = urllib.request.Request(URL + "/v1/embeddings", json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        data = json.load(r)["data"]
    out = []
    for d in sorted(data, key=lambda d: d["index"]):
        v = d["embedding"]
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        out.append([x / n for x in v])
    return out


def examples():
    rows = []
    for line in open(os.path.join(HERE, "examples.tsv"), encoding="utf-8"):
        if line.strip() and not line.startswith("#"):
            action, text = line.rstrip("\n").split("\t")
            rows.append((action, text))
    return rows


LEAD = (r"^(?:(?:oye|ay|ya|porfa|por favor|tantito|busca|buscame|ponme|pon|ponle|quiero ver|quiero|ver|"
        r"videos? de|algo de|canciones de|peliculas de|un video de|unos videos de|la|las|el|los|mi|mis|a|de)\s+)+")


def watch_target(text):
    """'watch' → ('play_tile', tile) when the sentence names a tile (or its singular), else ('search', topic)."""
    n = C.norm(text)
    for tile in C.TILES:
        forms = {tile, tile[:-1] if tile.endswith("s") else tile}
        if any(re.search(rf"\b{re.escape(f)}\b", n) for f in forms):
            return "play_tile", tile
    topic = re.sub(LEAD, "", n).strip()
    return ("search", topic) if topic else ("none", "")


def classify(vec, ex_vecs, ex_rows, threshold, margin=0.0):
    """The closest example's action, or none when it isn't close enough or another action is about as close."""
    best = {}
    for v, (action, _t) in zip(ex_vecs, ex_rows):
        s = sum(a * b for a, b in zip(vec, v))
        best[action] = max(best.get(action, -1.0), s)
    ranked = sorted(best.items(), key=lambda kv: -kv[1])
    (a1, s1), (_a2, s2) = ranked[0], ranked[1]
    if s1 < threshold or s1 - s2 < margin:
        return "none", s1
    return a1, s1


def main(models):
    rows = load()
    ex_rows = examples()
    for model in models:
        ex_vecs = embed([t for _a, t in ex_rows], model)
        todo = [(s, w, a) for s, w, a in rows if not C.by_rule(s)]
        t = time.monotonic()
        vecs = embed([s for s, _w, _a in todo], model)
        per = (time.monotonic() - t) / max(1, len(todo))
        one = []
        for s, _w, _a in todo[:10]:   # one at a time, as on the device
            t = time.monotonic()
            embed([s], model)
            one.append(time.monotonic() - t)
        print(f"\n{model}: {len(todo)} phrases past the rules; {statistics.median(one):.3f} s each (median, one at a time)")
        for threshold in (0.0, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7):
            for margin in (0.0, 0.03):
                ok, unasked, wrong = 0, 0, []
                by_phrase = dict(zip([s for s, _w, _a in todo], vecs))
                for said, want, warg in rows:
                    hit = C.by_rule(said)
                    if hit:
                        got, garg, score = hit[0], hit[1], 1.0
                    else:
                        got, score = classify(by_phrase[said], ex_vecs, ex_rows, threshold, margin)
                        garg = ""
                        if got == "watch":
                            got, garg = watch_target(said)
                    if right(want, warg, got, garg):
                        ok += 1
                    else:
                        unasked += got != "none" and want != got
                        wrong.append(f"    {said!r}: wanted {want} {warg}, got {got} {garg} ({score:.2f})")
                print(f"  threshold {threshold:.2f} margin {margin:.2f}: {ok}/{len(rows)} right; {unasked} not asked")
                if (threshold, margin) in ((0.55, 0.03), (0.6, 0.03)):
                    print("\n".join(wrong))


if __name__ == "__main__":
    main(sys.argv[1:])
