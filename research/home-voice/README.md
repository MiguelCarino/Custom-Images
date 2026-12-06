# Carino Home: the voice test (2026-12-06)

Carino Home is a planned kiosk image for older people: a TV, big tiles of YouTube channels (FreeTube), the TV's
own remote over HDMI-CEC, and push-to-talk voice for a short, fixed list of commands. This folder is the first
test: can a small local model tell which command a sentence means, in everyday Mexican Spanish, **without ever
doing something nobody asked for**? That last number matters most: someone who can't tell why the TV just
went quiet stops trusting it.

## What was tested

- `phrases.tsv`: 50 sentences as Whisper writes them down (lower case, no punctuation, fillers, a few
  mishearings), each with the action it means. 8 ask for something outside the list (the right answer: none).
- Actions: volume up and down, mute, pause, play, next, home, play a tile, search, the time, help, suspend,
  shut down, none.
- Every way starts with the same exact-phrase rules (`commands.py`, `by_rule`): they caught 24 of the 50,
  all 24 right, in no time. What they don't catch goes to:
  - **a language model** (`commands.py`, `by_model`) behind llama-server, its answer forced to the list by a JSON
    schema (`run_test.py`);
  - **or matching by meaning** (`embed_test.py`): an embedding model compares the sentence with example sentences
    per action (`examples.tsv`, none of them a test sentence); the closest wins only when it is close enough and
    clearly ahead of the second-closest action, else nothing is done. For "watch", the tile or the search topic
    is read from the sentence itself.
- All on CPU only, 4 cores of a Core Ultra 9 185H (`--cpus 4 --threads 4`), standing in for an N100-class mini
  PC; llama.cpp's `ghcr.io/ggml-org/llama.cpp:server`, router mode.

## Results (rules first, then the model; out of 50)

| What decides the rest | Right | Did something not asked | Time per sentence |
|---|---|---|---|
| Gemma 3 270M (language model) | 31 | 19 | 0.23 s |
| Qwen2.5 0.5B (language model) | 34 | 15 | 0.26 s |
| Qwen3 0.6B (language model) | 40 | 9 | 0.35 s |
| Qwen3 1.7B (language model) | 44 | 6 | 0.70 s |
| Qwen3-Embedding 0.6B (by meaning) | 39–43 | 6–7 | 0.03 s |
| **EmbeddingGemma 300M (by meaning), margin 0.03** | **43** | **1** | **0.014 s** |
| EmbeddingGemma 300M, threshold 0.65, margin 0.03 | 40 | 0 | 0.014 s |

The language models, even forced to the list, pick confidently and wrongly: "cállate" paused, "gracias" paused,
"apágale a la luz de la cocina" muted or suspended the TV. Matching by meaning says "nothing" when unsure, and
its misses were mostly that (the one wrong action: "más fuerte por favor" turned the volume down).

**Choice: rules, then EmbeddingGemma 300M by meaning** (319 MB, 14 ms), with a "busca …" / "ponme … de …" rule
for searches (most of its remaining misses) and a spoken question before suspend and shut down.

Caveat: the threshold and margin were chosen on these same 50 sentences, so they are optimistic. The next round
needs new sentences, and real voices.

## Round 2 (2026-12-06): open licences, the rules fixed, and speech

- **EmbeddingGemma's licence is Google's Gemma Terms of Use, not open source.** Open-licensed models in the same
  test (`embed_test.py`, `e5` with its `query: ` prefix): IBM Granite embedding 107M multilingual (Apache-2.0)
  matched it, 278M and paraphrase-multilingual-MiniLM (Apache-2.0) did slightly worse, multilingual-e5-small (MIT)
  much worse.
- **A bug in the rules:** a filler at the end ("más fuerte por favor") never matched, so those went to the model.
  Fixed, plus "espérate" for pause and a rule for searches ("busca …", "ponme canciones de …"): the rules now
  catch 30 of the 50, all right. Then Granite 107M: **46/50, none done that nobody asked, 5 ms**; EmbeddingGemma
  the same. **Choice: Granite 107M** (121 MB).
- **Speech** (`e2e_test.py`): Piper's es_MX "claude" voice (Apache-2.0; "ald" needs Piper 1.5, Fedora has 1.4.2)
  says each sentence, whisper.cpp writes it down (told the command words: its initial prompt), and the text, cleaned
  of capitals and punctuation, goes through the rules and Granite. Whisper base (q8_0): 31/50, 3 unasked, about
  1 s; small (q5_1): 36/50, 2 unasked, about 4 s. Most misses are the synthetic voice ("pone" for "ponme", single
  words slurred), so real voices decide between base and small. **Shipped: base** (`voice.conf` says how to change).
- The program itself (`files/purposes/home/usr/libexec/carino-voice --once`, Fedora's packages, `tests/home/voice.sh`):
  32/50, 1 unasked.

## Next: real voices (the Whisper half)

The sentences above are typed. What Whisper hears from an older voice, a TV playing in the room and a cheap mic
is the real test. To record:

1. Two or three older people, ideally with the mic the device would have (a remote with a mic, or a USB one) and
   the TV on at normal volume.
2. Each reads the 50 lines of `phrases.tsv` (the first column), one recording per line, in their own words when
   it comes more naturally ("bájale" or "bájale tantito": both fine).
3. Name the files by line and person: `01-ana.wav`, `02-ana.wav`, … (any format a phone records; they are
   converted). Put them in a folder `recordings/` here (not committed: voices are personal data).

Then the same test runs with whisper.cpp in front (models `base` and `small`, Spanish), and adds two numbers:
how often Whisper's text still leads to the right action, and how long the whole press-to-answer takes.

## Run it

```bash
# the models (once): Hugging Face, into a folder of your choice
#   language models: Qwen/Qwen2.5-0.5B-Instruct-GGUF, unsloth/Qwen3-0.6B-GGUF, unsloth/Qwen3-1.7B-GGUF,
#                    ggml-org/gemma-3-270m-it-GGUF
#   by meaning:      ggml-org/embeddinggemma-300M-GGUF, Qwen/Qwen3-Embedding-0.6B-GGUF
podman run --rm --cpus 4 -p 127.0.0.1:18080:8080 -v MODELS:/models:ro,Z ghcr.io/ggml-org/llama.cpp:server \
  --host 0.0.0.0 --port 8080 --models-dir /models --threads 4 -c 2048 --models-max 1
podman run --rm --cpus 4 -p 127.0.0.1:18081:8080 -v EMBED:/models:ro,Z ghcr.io/ggml-org/llama.cpp:server \
  --host 0.0.0.0 --port 8080 --models-dir /models --threads 4 -c 512 --embeddings --models-max 1
python3 run_test.py qwen2.5-0.5b-instruct-q4_k_m Qwen3-0.6B-Q4_K_M
python3 embed_test.py embeddinggemma-300M-Q8_0
```
