"""Run the 50 phrases through the rules and each model: python3 run_test.py MODEL... (llama-server on 127.0.0.1:18080).
Counts right, wrong and the dangerous kind of wrong: an action done that nobody asked for."""
import os
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import commands as C  # noqa: E402


def load():
    rows = []
    for line in open(os.path.join(HERE, "phrases.tsv"), encoding="utf-8"):
        if line.strip() and not line.startswith("#"):
            parts = line.rstrip("\n").split("\t")
            rows.append((parts[0], parts[1], C.norm(parts[2]) if len(parts) > 2 else ""))
    return rows


def right(want, warg, got, garg):
    if want != got:
        return False
    if want == "search":   # the topic: either contains the other
        return bool(garg) and (warg in garg or garg in warg)
    return want != "play_tile" or warg == garg


def main(models):
    rows = load()
    rule_hits = [(s, w, a, C.by_rule(s)) for s, w, a in rows]
    caught = [r for r in rule_hits if r[3]]
    print(f"rules: {len(caught)} of {len(rows)} phrases, "
          f"{sum(right(w, a, h[0], h[1]) for _s, w, a, h in caught)} right")
    for model in models:
        C.by_model("hola", model)   # load it first: the load isn't a command's time
        for mode in ("rules + model", "model alone"):
            ok, wrong, unasked, times = 0, [], 0, []
            for said, want, warg in rows:
                t = time.monotonic()
                if mode == "rules + model":
                    got, garg, how, _ = C.pick(said, model)
                else:
                    (got, garg), how = C.by_model(said, model), "model"
                if how == "model":
                    times.append(time.monotonic() - t)
                if right(want, warg, got, garg):
                    ok += 1
                else:
                    wrong.append(f"    {said!r}: wanted {want} {warg}, got {got} {garg} ({how})")
                    unasked += got != "none" and want != got
            print(f"\n{model} — {mode}: {ok}/{len(rows)} right; {unasked} did something not asked; "
                  f"model {statistics.median(times):.2f} s median, {max(times):.2f} s at most ({len(times)} asked)")
            print("\n".join(wrong))


if __name__ == "__main__":
    main(sys.argv[1:])
