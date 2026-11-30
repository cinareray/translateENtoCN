"""Pair every English string with its Chinese translation, straight from SRC and OUT.

No work folder is needed: the source is split again and the translated file is read along the
same parts. Literal parts must match exactly, so a file edited by hand into another structure is
reported as "unaligned" instead of being paired wrongly.
"""
from __future__ import annotations

import json
import os

from .jsonfile import JsonError, path_str, scan, selected
from .profile import load_profile
from .segment import restore
from .work import _list_sources, build_brief, is_json, out_name, split_any, src_path

_DEC = json.JSONDecoder()


class Unaligned(Exception):
    pass


def _align_md(fs, dst: str) -> dict[int, str]:
    out, pos = {}, 0
    parts = fs.parts
    for k, p in enumerate(parts):
        if isinstance(p, str):
            if not dst.startswith(p, pos):
                raise Unaligned(f"text differs near offset {pos}: {dst[pos:pos + 40]!r}")
            pos += len(p); continue
        if not dst.startswith(p["prefix"], pos):
            raise Unaligned(f"expected {p['prefix'][:40]!r} near offset {pos}")
        pos += len(p["prefix"])
        if p["render"] in ("yaml", "json"):
            try:
                val, end = _DEC.raw_decode(dst, pos)
            except ValueError:
                raise Unaligned(f"no quoted string near offset {pos}")
            if not isinstance(val, str):
                raise Unaligned(f"no quoted string near offset {pos}")
        else:
            nxt = parts[k + 1] if k + 1 < len(parts) else ""
            stop = p["suffix"] + (nxt if isinstance(nxt, str) else nxt["prefix"])
            end = dst.find(stop, pos) if stop else len(dst)
            if end < 0:
                raise Unaligned(f"end of a translated line not found near offset {pos}")
            val = dst[pos:end]
        if p["keep"] and val.startswith(p["keep"]):
            val = val[len(p["keep"]):]
        out[p["seg"]] = val
        pos = end
        if not dst.startswith(p["suffix"], pos):
            raise Unaligned(f"expected {p['suffix'][:40]!r} near offset {pos}")
        pos += len(p["suffix"])
    if pos != len(dst):
        raise Unaligned("translated file has extra text at the end")
    return out


def collect_pairs(src: str, out: str, profile: str | None):
    prof, _ = load_profile(profile)
    pairs, missing, unaligned, n_out = [], [], [], 0
    rels = _list_sources(src, prof)
    for rel in rels:
        dst_path = os.path.join(out, out_name(rel, prof.suffix))
        if not os.path.exists(dst_path):
            missing.append(out_name(rel, prof.suffix)); continue
        n_out += 1
        s_text = open(src_path(src, rel), encoding="utf-8").read()
        d_text = open(dst_path, encoding="utf-8").read()
        try:
            if is_json(rel):
                dmap = {tuple(p): v for _, _, p, v in scan(d_text)}
                for _, _, path, en in scan(s_text):
                    if selected(path, en, prof):
                        pairs.append({"file": rel, "where": path_str(path), "en": en, "zh": dmap.get(tuple(path))})
            else:
                fs = split_any(rel, s_text, prof)
                zh = _align_md(fs, d_text)
                for i, s in enumerate(fs.segs):
                    pairs.append({"file": rel, "where": f"{s['kind']} (line {s['line'] + 1})",
                                  "en": restore(s["en"], s["spans"]), "zh": zh.get(i)})
        except (Unaligned, JsonError, ValueError) as e:
            unaligned.append({"file": rel, "reason": str(e)[:200]})
    extra = []
    if os.path.isdir(out) and os.path.isdir(src):
        expected = {out_name(r, prof.suffix) for r in rels}
        tag = prof.suffix.rsplit(".", 1)[0] if prof.suffix.count(".") > 1 else prof.suffix
        for root, _, names in os.walk(out):
            for nm in names:
                r = os.path.relpath(os.path.join(root, nm), out)
                if tag in nm and r not in expected:
                    extra.append(r)
    coverage = {"src": os.path.abspath(src), "out": os.path.abspath(out), "profile": profile or "markdown",
                "files_src": len(rels), "files_out": n_out, "missing": missing, "unaligned": unaligned,
                "extra": sorted(extra)}
    return pairs, coverage, build_brief(prof)
