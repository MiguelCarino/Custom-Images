"""Carino Home's voice commands, as a test (research/home-voice/README.md): what someone said, as text → one action
from a fixed list. Exact phrases first (instant, no model); what they don't catch goes to a tiny model behind
llama-server whose answer is forced to the list by a JSON schema. The model never acts: it only picks."""
import json
import re
import time
import unicodedata
import urllib.request

ACTIONS = ["volume_up", "volume_down", "mute", "pause", "play", "next", "home", "play_tile", "search", "time", "help",
           "suspend", "shutdown", "none"]
TILES = ["noticias", "novelas", "pedro infante", "misa", "recetas"]


def norm(text):
    """Lower case, no accents or punctuation, single spaces: how the rules compare."""
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9ñ ]", " ", t).split())


# Exact phrases: (pattern on the normalized text, action). Strict on purpose: a sentence they don't fully match goes
# to the model, so "apagale a la luz de la cocina" never turns the TV off by a rule.
# Fillers around a command: "oye súbele tantito", "más fuerte por favor" (each takes its own space, so one at the
# end matches too; 2026-12-06: they didn't, and "más fuerte por favor" went to the model, which got it backwards).
_F = r"(?:oye|ay|ya|porfa|por favor|tantito|un poquito|un poco|ahorita|mijo|mija)"


def _cmd(core):
    return rf"(?:{_F}\s+)*(?:{core})(?:\s+{_F})*"


RULES = [
    (_cmd("subele|sube el volumen|subele al volumen|mas fuerte|mas volumen"), "volume_up"),
    (_cmd("bajale|baja el volumen|bajale al volumen|mas bajito|menos volumen"), "volume_down"),
    (_cmd("silencio|quitale el sonido|sin sonido|mute"), "mute"),
    (_cmd("pausa|pausalo|para el video|detenlo|esperate|espera|esperame"), "pause"),
    (_cmd("siguele|continua|play|ponle play|reanuda"), "play"),
    (_cmd("el que sigue|siguiente|el siguiente|pasale al siguiente|otro video"), "next"),
    (_cmd("inicio|al inicio|regresa al inicio|menu|al menu"), "home"),
    (_cmd("que hora es|que horas son"), "time"),
    (_cmd("ayuda|necesito ayuda|ayudame"), "help"),
    (_cmd("apaga la tele|apaga la television|apagalo|apaga todo"), "shutdown"),
    (_cmd("ponlo a dormir|suspendelo|suspende"), "suspend"),
]


def by_rule(text):
    n = norm(text)
    for pat, action in RULES:
        if re.fullmatch(pat, n):
            return action, ""
    m = re.fullmatch(r"(?:busca|buscame|ponme|pon|quiero ver)\s+(?:unos\s+|un\s+|algo\s+)?"
                     r"(?:videos?|canciones|musica|peliculas|algo)\s+(?:de|sobre)\s+(.+)|(?:busca|buscame)\s+(.+)", n)
    if m:   # "busca videos de mariachi", "ponme canciones de javier solis", "busca como hacer tamales"
        topic = (m.group(1) or m.group(2)).strip()
        tile = next((t for t in TILES if topic == t or topic == t.rstrip("s")), None)
        return ("play_tile", tile) if tile else ("search", topic)
    for tile in TILES:   # "ponme las noticias", "pon a pedro infante"
        if re.fullmatch(rf"(?:ponme|pon|quiero ver|ver)\s+(?:(?:a|la|las|el|los|mi|mis)\s+)?{tile}", n):
            return "play_tile", tile
    return None


SYSTEM = (
    "Eres el control por voz de una televisión para una persona mayor. Recibes lo que dijo (escrito por un "
    "reconocedor de voz, puede tener errores) y eliges UNA acción de la lista. Si no es claramente una de ellas, "
    "elige none. Nunca inventes acciones.\n"
    "Acciones:\n"
    "volume_up: subir el volumen (también si dice que no oye)\n"
    "volume_down: bajar el volumen (también si dice que está muy fuerte)\n"
    "mute: quitar el sonido\n"
    "pause: pausar el video\n"
    "play: seguir con el video\n"
    "next: el siguiente video (también si no le gusta el que ve)\n"
    "home: regresar al inicio\n"
    f"play_tile: poner una de estas secciones: {', '.join(TILES)}. argument = la sección, tal cual\n"
    "search: buscar videos de un tema. argument = el tema, en pocas palabras\n"
    "time: decir la hora\n"
    "help: pedir ayuda a la familia o a Carino\n"
    "suspend: dejar la tele en reposo\n"
    "shutdown: apagar la tele (solo la tele, no otras cosas de la casa)\n"
    "none: cualquier otra cosa (llamadas, el clima, cuentas, luces, plática)\n"
    "argument va vacío salvo en play_tile y search."
)
EXAMPLES = [("no oigo bien", "volume_up", ""), ("ponme a cantinflas", "search", "cantinflas"),
            ("quiero ver las noticias", "play_tile", "noticias"), ("prende el ventilador", "none", "")]
SCHEMA = {"type": "object", "properties": {"action": {"type": "string", "enum": ACTIONS},
                                           "argument": {"type": "string", "maxLength": 60}},
          "required": ["action", "argument"], "additionalProperties": False}


def by_model(text, model, url="http://127.0.0.1:18080"):
    msgs = [{"role": "system", "content": SYSTEM}]
    for said, action, arg in EXAMPLES:
        msgs += [{"role": "user", "content": said},
                 {"role": "assistant", "content": json.dumps({"action": action, "argument": arg}, ensure_ascii=False)}]
    msgs.append({"role": "user", "content": text})
    body = {"model": model, "messages": msgs, "temperature": 0, "max_tokens": 60,
            "response_format": {"type": "json_schema", "json_schema": {"name": "command", "schema": SCHEMA}},
            "chat_template_kwargs": {"enable_thinking": False}}
    req = urllib.request.Request(url + "/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        out = json.load(r)["choices"][0]["message"]["content"]
    d = json.loads(out)
    action, arg = d.get("action", "none"), norm(d.get("argument", ""))
    if action == "play_tile" and arg not in TILES:   # a section that doesn't exist: search for it instead
        action = "search" if arg else "none"
    return action if action in ACTIONS else "none", arg


def pick(text, model):
    """(action, argument, 'rule' or 'model', seconds)."""
    t = time.monotonic()
    hit = by_rule(text)
    if hit:
        return hit[0], hit[1], "rule", time.monotonic() - t
    action, arg = by_model(text, model)
    return action, arg, "model", time.monotonic() - t
