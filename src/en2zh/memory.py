"""Translation memory (TM): reuse verified translations across runs, files and projects.

The memory is one JSON file. By default it is `OUT/.en2zh-tm.json`, next to the translations, so
it is committed and shared together with them; `--tm PATH` points several projects at one file.

    {
      "version": 1,
      "target": "zh-Hans",
      "entries": {"<English, with ⟦n⟧ placeholders>": "<Chinese, same placeholders>", ...},
      "files": {"<translated file, relative to the memory file>": {"source": "<sha256>", "output": "<sha256>"}}
    }

Keys are the protected English strings, so a sentence that differs only in its code, link or
format placeholder (``Call `foo` first`` / ``Call `bar` first``) is still a hit.

- `prepare` looks every string up; a hit that passes the checks is reused and not sent to a
  translator. Identical strings within one run are translated once.
- `assemble` adds every string of every verified file it writes, and records the hashes of the
  source and the written file.
- Hand edits are kept: when a translated file changed after en2zh wrote it but its source did not,
  `prepare` reads the edited strings back into the memory before looking anything up.
- `tm-import` fills the memory from translations made earlier or elsewhere; `tm-prune` drops
  entries no source string uses any more.
"""
from __future__ import annotations

import hashlib
import json
import os

FILE_NAME = ".en2zh-tm.json"
VERSION = 1


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def resolve(path: str | None, out: str | None) -> str | None:
    """The memory file: an explicit path, else OUT/.en2zh-tm.json, else none."""
    if path:
        return os.path.abspath(path)
    if out:
        return os.path.abspath(os.path.join(out, FILE_NAME))
    return None


class Memory:
    def __init__(self, path: str):
        self.path = path
        self.entries: dict[str, str] = {}
        self.files: dict[str, dict] = {}
        self.changed = False
        if os.path.exists(path):
            try:
                data = json.load(open(path, encoding="utf-8"))
            except ValueError as e:
                raise SystemExit(f"translation memory {path} is not valid JSON: {e}")
            if data.get("version") != VERSION:
                raise SystemExit(f"translation memory {path}: unsupported version {data.get('version')!r}")
            self.entries = dict(data.get("entries") or {})
            self.files = dict(data.get("files") or {})

    def __len__(self):
        return len(self.entries)

    def get(self, en: str) -> str | None:
        return self.entries.get(en)

    def put(self, en: str, zh: str):
        if self.entries.get(en) != zh:
            self.entries[en] = zh
            self.changed = True

    def _key(self, dst: str) -> str:
        return os.path.relpath(os.path.abspath(dst), os.path.dirname(self.path)).replace(os.sep, "/")

    def file_record(self, dst: str) -> dict | None:
        return self.files.get(self._key(dst))

    def record_file(self, dst: str, src_text: str, dst_text: str):
        rec = {"source": sha(src_text), "output": sha(dst_text)}
        k = self._key(dst)
        if self.files.get(k) != rec:
            self.files[k] = rec
            self.changed = True

    def save(self):
        if not self.changed:
            return
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        data = {"version": VERSION, "target": "zh-Hans",
                "entries": dict(sorted(self.entries.items())), "files": dict(sorted(self.files.items()))}
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.write("\n")
        os.replace(tmp, self.path)
        self.changed = False


def _reprotect(text: str, spans: list[str]) -> str | None:
    """Turn a rendered translation back into the ⟦n⟧ form of its source segment."""
    from .segment import PH
    for i in sorted(range(len(spans)), key=lambda i: -len(spans[i])):
        if spans[i] not in text:
            return None
        text = text.replace(spans[i], PH.format(i), 1)
    return text


def aligned_strings(rel: str, src_text: str, dst_text: str, prof) -> list[tuple[str, str]]:
    """(English, Chinese) pairs of a translated file, both in protected ⟦n⟧ form, checked.

    Raises pairs.Unaligned / JsonError / ValueError when the file cannot be paired with its source.
    """
    from .checks import check_string
    from .jsonfile import scan, selected
    from .pairs import _align_md
    from .work import is_json, split_any

    fs = split_any(rel, src_text, prof)
    if is_json(rel):
        dmap = {tuple(p): v for _, _, p, v in scan(dst_text)}
        paths = [p for _, _, p, v in scan(src_text) if selected(p, v, prof)]
        zh = {i: dmap.get(tuple(p)) for i, p in enumerate(paths)}
    else:
        zh = _align_md(fs, dst_text)
    out = []
    for i, s in enumerate(fs.segs):
        z = zh.get(i)
        if not isinstance(z, str):
            continue
        z = _reprotect(z, s["spans"])
        if z is not None and not check_string(s["en"], z, prof, s["kind"])[0]:
            out.append((s["en"], z))
    return out


def learn_file(mem: Memory, rel: str, src_text: str, dst: str, prof) -> int:
    """Read every string of a translated file into the memory; returns how many were taken."""
    dst_text = open(dst, encoding="utf-8").read()
    got = aligned_strings(rel, src_text, dst_text, prof)
    for en, zh in got:
        mem.put(en, zh)
    mem.record_file(dst, src_text, dst_text)
    return len(got)


def hand_edited(mem: Memory, src_text: str, dst: str) -> bool:
    """True when DST changed after en2zh wrote it while its source stayed the same."""
    rec = mem.file_record(dst)
    if not rec or not os.path.exists(dst) or rec.get("source") != sha(src_text):
        return False
    return rec.get("output") != sha(open(dst, encoding="utf-8").read())
