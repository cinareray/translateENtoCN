"""JSON files: translate selected string values, keep everything else byte-identical.

The source text is scanned once to find where every string value sits. Only those byte ranges
are replaced on output, so keys, numbers, untranslated strings (including their escapes),
indentation and key order stay exactly as they were.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from json.decoder import scanstring

from .profile import Profile
from .segment import PH, PROTECT, FileSegments, worth_translating

WS = re.compile(r"[ \t\n\r]*")
_DECODER = json.JSONDecoder()

# interpolation placeholders used by i18n libraries and printf-style formatting
INTERP = re.compile(
    r"\{\{[^{}]*\}\}"                                  # {{name}}  (i18next, Handlebars, Angular)
    r"|\$\{[^{}]*\}"                                   # ${name}
    r"|\{[A-Za-z_$][\w.$-]*\}|\{\d+\}"                 # {name} {0}
    r"|%(?:\d+\$)?[-+0#]*\d*(?:\.\d+)?(?:ll|l|h)?[sdifuxXoeEgGcp@]"  # %s %d %1$s %.2f %@
    r"|%\([A-Za-z_]\w*\)[sdif]"                        # %(name)s
    r"|\$t\([^)]*\)"                                   # $t(key)  (i18next nesting)
    r"|@:[\w.]+|@\.\w+:[\w.]+"                         # @:key  (vue-i18n linked messages)
)
ICU_START = re.compile(r"\{\s*[A-Za-z_]\w*\s*,\s*(?:plural|selectordinal|select)\s*,")
ICU_ARG = re.compile(r"\{\s*[A-Za-z_]\w*\s*(?:,\s*(\w+)\s*,?)?")
ICU_SEL = re.compile(r"\s*(?:offset:\d+\s+)?(?:=\d+|[A-Za-z_]\w*)\s*\{")

# values that look like code, not text: URLs, paths, ids, enum values, locale codes, colors, ...
IDENT = re.compile(
    r"[_/\\#@$<>=|]|\w\.\w|\w:\w|\d|[a-z][A-Z]"       # snake_case, a/b, a.b, camelCase, digits
)
LOWER_WORD = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")    # dark, auto, primary-button
LOCALE = re.compile(r"^[a-z]{2,3}(?:[-_][A-Za-z]{2,4})*$")


class JsonError(ValueError):
    pass


def _no_dup(pairs):
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        dup = next(k for k in keys if keys.count(k) > 1)
        raise JsonError(f"duplicate key {dup!r}")
    return dict(pairs)


def strict_load(text: str):
    return json.loads(text.lstrip("\ufeff"), object_pairs_hook=_no_dup)


def scan(text: str) -> list[tuple[int, int, list, str]]:
    """Return (start, end, path, value) for every string value (keys are not included)."""
    found: list = []

    def ws(i):
        return WS.match(text, i).end()

    def value(i, path):
        i = ws(i)
        if i >= len(text):
            raise JsonError("unexpected end of file")
        c = text[i]
        if c == "{":
            i = ws(i + 1)
            if text[i] == "}":
                return i + 1
            while True:
                i = ws(i)
                if text[i] != '"':
                    raise JsonError(f"expected a key at offset {i}")
                key, i = scanstring(text, i + 1)
                i = ws(i)
                if text[i] != ":":
                    raise JsonError(f"expected ':' at offset {i}")
                i = ws(value(i + 1, path + [key]))
                if text[i] == ",":
                    i += 1; continue
                if text[i] == "}":
                    return i + 1
                raise JsonError(f"expected ',' or '}}' at offset {i}")
        if c == "[":
            i = ws(i + 1)
            if text[i] == "]":
                return i + 1
            n = 0
            while True:
                i = ws(value(i, path + [n]))
                n += 1
                if text[i] == ",":
                    i += 1; continue
                if text[i] == "]":
                    return i + 1
                raise JsonError(f"expected ',' or ']' at offset {i}")
        if c == '"':
            s, j = scanstring(text, i + 1)
            found.append((i, j, path, s))
            return j
        _, j = _DECODER.raw_decode(text, i)
        return j

    start = 1 if text.startswith("\ufeff") else 0
    end = ws(value(start, []))
    if end != len(text):
        raise JsonError(f"extra data at offset {end}")
    return found


def path_str(path: list) -> str:
    out = ""
    for p in path:
        out += f"[{p}]" if isinstance(p, int) else (("." if out else "") + p)
    return out or "$"


def last_key(path: list):
    return next((p for p in reversed(path) if isinstance(p, str)), None)


def looks_like_code(v: str) -> bool:
    s = v.strip().rstrip(".!?:…")
    if not s or re.search(r"\s", s):
        return False
    return bool(IDENT.search(s) or LOWER_WORD.match(s) or LOCALE.match(s))


def selected(path: list, value: str, prof: Profile) -> bool:
    key = last_key(path)
    if key is not None and key in prof.json_skip_keys:
        return False
    if prof.json_translate_keys and key not in prof.json_translate_keys:
        return False
    if prof.json_skip_identifiers and looks_like_code(value):
        return False
    return worth_translating(protect_json(value)[0])


def _icu_struct(s: str) -> list[tuple[bool, str]]:
    """Split an ICU MessageFormat string into (is_structure, text) pieces."""
    pieces: list[tuple[bool, str]] = []

    def add(struct, t):
        if t:
            if pieces and pieces[-1][0] == struct:
                pieces[-1] = (struct, pieces[-1][1] + t)
            else:
                pieces.append((struct, t))

    def message(i, depth):
        while i < len(s):
            c = s[i]
            if c == "{":
                i = argument(i, depth)
            elif c == "}" and depth:
                return i
            elif c == "#" and depth:
                add(True, c); i += 1
            elif c == "'" and i + 1 < len(s) and s[i + 1] in "{}#'":
                j = s.find("'", i + 1)
                j = len(s) - 1 if j < 0 else j
                add(True, s[i:j + 1]); i = j + 1
            else:
                add(False, c); i += 1
        return i

    def argument(i, depth):
        m = ICU_ARG.match(s, i)
        if not m:
            add(False, "{"); return i + 1
        kind = m.group(1)
        if kind in ("plural", "selectordinal", "select"):
            add(True, m.group(0)); i = m.end()
            while i < len(s):
                sm = ICU_SEL.match(s, i)
                if not sm:
                    break
                add(True, sm.group(0))
                i = message(sm.end(), depth + 1)
                if i < len(s):
                    add(True, "}"); i += 1
            k = WS.match(s, i).end()
            add(True, s[i:k + 1]); return k + 1
        j = s.find("}", i)          # {name} or {n, number, ::currency/EUR}
        j = len(s) - 1 if j < 0 else j
        add(True, s[i:j + 1]); return j + 1

    message(0, 0)
    return pieces


def protect_json(text: str) -> tuple[str, list[str]]:
    """Like segment.protect, plus interpolation placeholders and ICU plural/select structure."""
    spans: list[str] = []

    def keep(t):
        spans.append(t)
        return PH.format(len(spans) - 1)

    pieces = _icu_struct(text) if ICU_START.search(text) else [(False, text)]
    out = []
    for struct, t in pieces:
        if struct:
            out.append(keep(t))
            continue
        pos = 0
        for m in sorted(list(PROTECT.finditer(t)) + list(INTERP.finditer(t)), key=lambda m: m.start()):
            if m.start() < pos:
                continue
            out.append(t[pos:m.start()]); out.append(keep(m.group(0))); pos = m.end()
        out.append(t[pos:])
    return "".join(out), spans


def split_json(rel: str, text: str, prof: Profile) -> FileSegments:
    fs = FileSegments(rel)
    strict_load(text)
    pos = 0
    for start, end, path, value in scan(text):
        if not selected(path, value, prof):
            continue
        body, spans = protect_json(value)
        fs.lit(text[pos:start])
        sid = len(fs.segs)
        fs.segs.append({"kind": f"json:{path_str(path)[:120]}", "en": body, "spans": spans, "line": 0})
        fs.parts.append({"seg": sid, "render": "json", "prefix": "", "suffix": "", "keep": ""})
        pos = end
    fs.lit(text[pos:])
    return fs


def verify_json(src: str, dst: str, prof: Profile) -> list[str]:
    from .checks import TRAD_ONLY
    try:
        a = strict_load(src)
    except ValueError as e:
        return [f"source is not valid JSON: {e}"]
    try:
        b = strict_load(dst)
    except ValueError as e:
        return [f"translation is not valid JSON: {str(e)[:200]}"]
    problems: list[str] = []

    def walk(x, y, path):
        if len(problems) > 20:
            return
        if isinstance(x, dict):
            if not isinstance(y, dict) or list(x) != list(y):
                problems.append(f"keys differ at {path_str(path)}"); return
            for k in x:
                walk(x[k], y[k], path + [k])
        elif isinstance(x, list):
            if not isinstance(y, list) or len(x) != len(y):
                problems.append(f"list length differs at {path_str(path)}"); return
            for i, (p, q) in enumerate(zip(x, y)):
                walk(p, q, path + [i])
        elif isinstance(x, str) and isinstance(y, str) and x != y:
            if not selected(path, x, prof):
                problems.append(f"value changed at {path_str(path)}")
            elif Counter(protect_json(x)[1]) != Counter(protect_json(y)[1]):
                problems.append(f"placeholders/code changed at {path_str(path)}")
        elif type(x) is not type(y) or x != y:
            problems.append(f"value changed at {path_str(path)}")

    walk(a, b, [])
    trad = sorted(set(dst) & TRAD_ONLY)
    if trad:
        problems.append("traditional characters " + "".join(trad))
    return problems
