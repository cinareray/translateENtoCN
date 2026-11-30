"""Split a Markdown file (optional YAML front matter) into translatable segments and literal text.

A file becomes a list of parts. A part is either a literal string (copied unchanged) or a
segment reference. Segments carry the English text with protected spans (inline code, link
targets, URLs, HTML tags) replaced by placeholders like ⟦0⟧, so the translator cannot damage them.
"""
from __future__ import annotations

import json
import re

import yaml

from .profile import Profile

PH = "⟦{}⟧"
PH_RE = re.compile(r"⟦(\d+)⟧")
LETTERS = re.compile(r"[A-Za-z]")

# spans that must survive translation byte for byte
PROTECT = re.compile(
    r"(`+)(?:.+?)\1"                       # inline code
    r"|(?<=\])\([^)\s]*(?:\s+\"[^\"]*\")?\)"  # link / image target after "]": (url "title")
    r"|(?<=\])\[[^\]]*\]"                     # reference link label after "]": [ref]
    r"|<!--.*?-->"                          # inline HTML comment
    r"|<[A-Za-z/!][^>]*>"                   # HTML tag or autolink
    r"|https?://[^\s)<>\]]+"                # bare URL
    r"|\{#[^}]*\}"                          # heading anchor {#id}
    r"|&[A-Za-z]+;|&#\d+;"                  # HTML entity
)

FM_LINE = re.compile(r"^(\s*(?:- )?)([A-Za-z0-9_.-]+):(\s+)(.*)$")
FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
HEADING = re.compile(r"^(\s{0,3}#{1,6}\s+)(.*?)(\s+#+\s*)?$")
HR = re.compile(r"^\s{0,3}([-*_])(\s*\1){2,}\s*$")
LIST = re.compile(r"^(\s*(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?)(.*)$")
QUOTE = re.compile(r"^(\s*(?:>\s?)+)(.*)$")
TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
REFDEF = re.compile(r"^\s{0,3}\[[^\]^]+\]:\s*\S+")
FOOTNOTE = re.compile(r"^(\s{0,3}\[\^[^\]]+\]:\s*)(.*)$")
HTML_BLOCK = re.compile(r"^\s{0,3}<(?:/?[A-Za-z][^>]*|!--)")


def protect(text: str) -> tuple[str, list[str]]:
    spans: list[str] = []

    def sub(m):
        spans.append(m.group(0))
        return PH.format(len(spans) - 1)

    return PROTECT.sub(sub, text), spans


def restore(text: str, spans: list[str]) -> str:
    return PH_RE.sub(lambda m: spans[int(m.group(1))], text)


def worth_translating(text: str) -> bool:
    return bool(LETTERS.search(PH_RE.sub("", text)))


class FileSegments:
    def __init__(self, rel: str):
        self.rel = rel
        self.parts: list = []      # str | {"seg": id, "render": ..., ...}
        self.segs: list[dict] = []

    def lit(self, s: str):
        if self.parts and isinstance(self.parts[-1], str):
            self.parts[-1] += s
        else:
            self.parts.append(s)

    def seg(self, kind: str, text: str, render: str, prefix: str = "", suffix: str = "",
            keep: str = "", line: int = 0, raw_spans: bool = True):
        """Register a segment; falls back to a literal when there is nothing to translate."""
        body, spans = protect(text) if raw_spans else (text, [])
        if not worth_translating(body):
            self.lit(self._render_literal(render, prefix, keep + text, suffix))
            return
        sid = len(self.segs)
        self.segs.append({"kind": kind, "en": body, "spans": spans, "line": line})
        self.parts.append({"seg": sid, "render": render, "prefix": prefix, "suffix": suffix, "keep": keep})

    @staticmethod
    def _render_literal(render, prefix, text, suffix):
        if render == "yaml":
            return prefix + json.dumps(text, ensure_ascii=False) + suffix
        return prefix + text + suffix


def _yaml_value(raw: str):
    try:
        return yaml.safe_load("v: " + raw)["v"]
    except Exception:
        return None


def split_file(rel: str, text: str, prof: Profile) -> FileSegments:
    fs = FileSegments(rel)
    lines = text.split("\n")
    i = 0
    if lines and lines[0] == "---":
        try:
            end = lines.index("---", 1)
        except ValueError:
            end = -1
        if end > 0:
            fs.lit("---\n")
            _front_matter(fs, lines[1:end], prof, base=1)
            fs.lit("---")
            i = end + 1
            if i < len(lines):
                fs.lit("\n")
    if prof.translate_body:
        _body(fs, lines[i:], prof, base=i)
    else:
        fs.lit("\n".join(lines[i:]))
    return fs


def _front_matter(fs: FileSegments, lines: list[str], prof: Profile, base: int):
    keys = set(prof.fm_translate)
    j = 0
    while j < len(lines):
        l = lines[j]
        m = FM_LINE.match(l)
        if not m or m.group(2) not in keys:
            fs.lit(l + "\n"); j += 1; continue
        lead, key, sep, raw = m.groups()
        prefix = f"{lead}{key}:{sep}"
        if raw.strip().startswith(("|", ">")):
            # block scalar: gather the more-indented lines that follow
            indent = len(lead) - len(lead.lstrip()) + (2 if lead.strip().startswith("-") else 0)
            block = []
            k = j + 1
            while k < len(lines) and (not lines[k].strip() or len(lines[k]) - len(lines[k].lstrip()) > indent):
                block.append(lines[k]); k += 1
            while block and not block[-1].strip():
                k -= 1; block.pop()
            ind = min((len(b) - len(b.lstrip()) for b in block if b.strip()), default=0)
            value = _yaml_value(raw + "\n" + "\n".join("  " + b[ind:] for b in block))
            consumed = k - j
        else:
            value = _yaml_value(raw)
            consumed = 1
        if not isinstance(value, str) or not value.strip():
            fs.lit("\n".join(lines[j:j + consumed]) + "\n"); j += consumed; continue
        if not worth_translating(protect(value)[0]):
            fs.lit("\n".join(lines[j:j + consumed]) + "\n"); j += consumed; continue
        keep = ""
        rx = prof.fm_keep_prefix.get(key)
        if rx:
            km = rx.match(value)
            if km:
                keep, value = value[:km.end()], value[km.end():]
        fs.seg(f"fm:{key}", value, render="yaml", prefix=prefix, suffix="\n", keep=keep, line=base + j)
        j += consumed


def _split_table_row(line: str) -> list[str]:
    cells, cur, tick = [], "", False
    s = line.strip()
    if s.startswith("|"): s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"): s = s[:-1]
    for ch in s:
        if ch == "`": tick = not tick
        if ch == "|" and not tick and not cur.endswith("\\"):
            cells.append(cur); cur = ""
        else:
            cur += ch
    cells.append(cur)
    return cells


def _body(fs: FileSegments, lines: list[str], prof: Profile, base: int):
    n = len(lines)
    j = 0
    in_fence = None
    in_comment = False
    prev_blank = True
    while j < n:
        l = lines[j]
        nl = "\n" if j < n - 1 else ""
        ln = base + j
        if in_fence:
            fs.lit(l + nl)
            if FENCE.match(l) and l.strip().startswith(in_fence): in_fence = None
            j += 1; continue
        if in_comment:
            fs.lit(l + nl)
            if "-->" in l: in_comment = False
            j += 1; continue
        fm = FENCE.match(l)
        if fm:
            in_fence = fm.group(1)[0] * 3; fs.lit(l + nl); j += 1; prev_blank = False; continue
        if l.lstrip().startswith("<!--") and "-->" not in l:
            in_comment = True; fs.lit(l + nl); j += 1; continue
        lit_rule = next((r for r in prof.literal_lines if r.pattern.search(l)), None)
        if lit_rule:
            fs.lit(lit_rule.pattern.sub(lit_rule.replace, l, count=1) + nl); j += 1; prev_blank = False; continue
        if any(p.search(l) for p in prof.skip_lines) or not l.strip() or HR.match(l) or REFDEF.match(l) \
                or HTML_BLOCK.match(l) or not LETTERS.search(l):
            fs.lit(l + nl); prev_blank = not l.strip(); j += 1; continue
        if prev_blank and (l.startswith("    ") or l.startswith("\t")) and not LIST.match(l):
            fs.lit(l + nl); j += 1; continue  # indented code block
        m = HEADING.match(l)
        if m:
            fs.seg("heading", m.group(2), render="inline", prefix=m.group(1), suffix=(m.group(3) or "") + nl, line=ln)
            j += 1; prev_blank = False; continue
        if l.lstrip().startswith("|") and j + 1 <= n:
            row = _split_table_row(l)
            if TABLE_SEP.match(l):
                fs.lit(l + nl); j += 1; continue
            fs.lit("|")
            for c in row:
                txt = c.strip()
                lead = c[:len(c) - len(c.lstrip())] or " "
                trail = c[len(c.rstrip()):] or " "
                if txt:
                    fs.seg("table-cell", txt, render="inline", prefix=lead, suffix=trail + "|", line=ln)
                else:
                    fs.lit(c + "|")
            fs.lit(nl); j += 1; prev_blank = False; continue
        # paragraph-like blocks: list item, quote, footnote or plain paragraph, plus continuation lines
        mm = LIST.match(l) or FOOTNOTE.match(l)
        mq = QUOTE.match(l)
        if mm:
            prefix, text, kind = mm.group(1), mm.group(2), "list-item"
            cont_indent = len(prefix)
        elif mq:
            prefix, text, kind = mq.group(1), mq.group(2), "quote"
            cont_indent = None
        else:
            prefix, text, kind = l[:len(l) - len(l.lstrip())], l.strip(), "paragraph"
            cont_indent = len(prefix)
        k = j + 1
        while k < n:
            c = lines[k]
            if not c.strip() or FENCE.match(c) or HEADING.match(c) or HR.match(c) or LIST.match(c) \
                    or c.lstrip().startswith("|") or HTML_BLOCK.match(c) \
                    or any(r.pattern.search(c) for r in prof.literal_lines) or any(p.search(c) for p in prof.skip_lines):
                break
            if kind == "quote":
                cq = QUOTE.match(c)
                if not cq or cq.group(1).strip() != prefix.strip(): break
                text += " " + cq.group(2).strip()
            else:
                if QUOTE.match(c): break
                if kind == "list-item" and len(c) - len(c.lstrip()) < min(cont_indent, 2): break
                text += " " + c.strip()
            k += 1
        end_nl = "\n" if k < n else ""
        fs.seg(kind, text, render="inline", prefix=prefix, suffix=end_nl, line=ln)
        j = k; prev_blank = False


def render(fs: FileSegments, zh: dict[int, str]) -> str:
    out = []
    for p in fs.parts:
        if isinstance(p, str):
            out.append(p); continue
        s = fs.segs[p["seg"]]
        text = p["keep"] + restore(zh[p["seg"]], s["spans"])
        if p["render"] in ("yaml", "json"):
            out.append(p["prefix"] + json.dumps(text, ensure_ascii=False) + p["suffix"])
        else:
            out.append(p["prefix"] + text + p["suffix"])
    return "".join(out)
