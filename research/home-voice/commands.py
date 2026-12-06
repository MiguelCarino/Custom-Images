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
FILL = r"(?:(?:oye|ay|ya|porfa|por favor|tantito|un poquito|un poco|ahorita)\s*)*"
RULES = [
    (rf"{FILL}(?:subele|sube el volumen|subele al volumen|mas fuerte|mas volumen){FILL}", "volume_up"),
    (rf"{FILL}(?:bajale|baja el volumen|bajale al volumen|mas bajito|menos volumen){FILL}", "volume_down"),
    (rf"{FILL}(?:silencio|quitale el sonido|sin sonido|mute){FILL}", "mute"),
    (rf"{FILL}(?:pausa|pausalo|para el video|detenlo){FILL}", "pause"),
    (rf"{FILL}(?:siguele|continua|play|ponle play|reanuda){FILL}", "play"),
    (rf"{FILL}(?:el que sigue|siguiente|el siguiente|pasale al siguiente|otro video){FILL}", "next"),
    (rf"{FILL}(?:inicio|al inicio|regresa al inicio|menu|al menu){FILL}", "home"),
    (rf"{FILL}(?:que hora es|que horas son){FILL}", "time"),
    (rf"{FILL}(?:ayuda|necesito ayuda|ayudame){FILL}", "help"),
    (rf"{FILL}(?:apaga la tele|apaga la television|apagalo|apaga todo){FILL}", "shutdown"),
    (rf"{FILL}(?:ponlo a dormir|suspendelo|suspende){FILL}", "suspend"),
]


def by_rule(text):
    n = norm(text)
    for pat, action in RULES:
        if re.fullmatch(pat, n):
            return action, ""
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
