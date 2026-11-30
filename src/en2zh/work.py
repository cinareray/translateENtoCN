"""The work folder: prepare (split + chunk), check, assemble, verify."""
from __future__ import annotations

import glob
import json
import os
import sys
from fnmatch import fnmatch
from importlib import resources

from .checks import check_string
from .profile import Profile, load_profile
from .segment import FileSegments, render, split_file
from .jsonfile import JsonError, split_json, verify_json
from .verify import verify_pair

MD_EXT = (".md", ".markdown")


def is_json(rel: str) -> bool:
    return rel.lower().endswith(".json")


def _list_sources(src: str, prof: Profile) -> list[str]:
    if os.path.isfile(src):
        return [os.path.basename(src)]
    tag = _tag(prof.suffix)
    out = []
    for p in sorted(glob.glob(os.path.join(src, "**", "*"), recursive=True)):
        name = os.path.basename(p)
        if not os.path.isfile(p) or tag in name or ".zh-Han" in name:
            continue
        if any(fnmatch(name, g) for g in prof.include) and not any(fnmatch(name, g) for g in prof.exclude):
            out.append(os.path.relpath(p, src))
    return out


def src_path(src: str, rel: str) -> str:
    return src if os.path.isfile(src) else os.path.join(src, rel)


def _tag(suffix: str) -> str:
    """'.zh-Hans.md' -> '.zh-Hans' (the part added before the file extension)."""
    for ext in MD_EXT:
        if suffix.endswith(ext):
            return suffix[: -len(ext)]
    return suffix


def out_name(rel: str, suffix: str) -> str:
    if is_json(rel):
        return rel[:-5] + _tag(suffix) + rel[-5:]
    base = rel
    for ext in MD_EXT:
        if base.endswith(ext):
            base = base[: -len(ext)]
            break
    return base + suffix


def split_any(rel: str, text: str, prof: Profile) -> FileSegments:
    return split_json(rel, text, prof) if is_json(rel) else split_file(rel, text, prof)


def verify_any(rel: str, src_text: str, dst_text: str, prof: Profile) -> list[str]:
    return verify_json(src_text, dst_text, prof) if is_json(rel) else verify_pair(src_text, dst_text, prof)


def build_brief(prof: Profile) -> str:
    rules = (resources.files("en2zh") / "rules.md").read_text(encoding="utf-8")
    parts = [rules.rstrip()]
    if prof.rules.strip():
        parts.append(f"## Extra rules for this profile ({prof.name})\n\n{prof.rules.strip()}")
    if prof.required:
        parts.append("## Required forms\n\n" + "\n".join(f"- `{k}` -> `{v}`" for k, v in prof.required.items()))
    if prof.forbid_ascii_quote:
        parts.append("## Quotes\n\nNever output an ASCII double quote `\"`; use “ ” instead.")
    if prof.glossary:
        rows = ["| English | Use (zh-Hans) | Do not use |", "|---|---|---|"]
        for g in prof.glossary:
            rows.append(f"| {g['en']} | {g['zh']} | {'、'.join(g.get('avoid', []) or [])} |")
        parts.append("## Glossary (mainland terms)\n\n" + "\n".join(rows))
    return "\n\n".join(parts) + "\n"


def prepare(src: str, work: str, profile: str | None, out: str | None, only_missing: bool,
            chunk_chars: int = 25000, tm: str | None = None, use_tm: bool = True) -> dict:
    """Split SRC into chunks of strings that still need a translator.

    With a translation memory (TM_PATH, or OUT/.en2zh-tm.json when OUT is given), strings already in
    the memory are reused instead of being sent, and strings repeated within the run are sent once.
    """
    from .memory import Memory, hand_edited, learn_file, resolve
    prof, prof_src = load_profile(profile)
    for d in ("src", "out"):
        os.makedirs(os.path.join(work, d), exist_ok=True)
        if glob.glob(os.path.join(work, d, "*.json")):
            raise SystemExit(f"{work}/{d} is not empty; use a new work folder")
    tm_file = resolve(tm, out) if use_tm else None
    mem = Memory(tm_file) if tm_file else None
    files, segs, skipped, invalid, edits = [], [], 0, [], []
    for rel in _list_sources(src, prof):
        text = open(src_path(src, rel), encoding="utf-8").read()
        dst = os.path.join(out, out_name(rel, prof.suffix)) if out else None
        if mem is not None and dst and hand_edited(mem, text, dst):
            try:
                n = learn_file(mem, rel, text, dst, prof)
                edits.append(f"{out_name(rel, prof.suffix)} ({n} strings)")
            except Exception as e:  # the edit changed the structure; keep the memory as it is
                edits.append(f"{out_name(rel, prof.suffix)} (not read: {str(e)[:80]})")
        if only_missing and dst and os.path.exists(dst):
            skipped += 1
            continue
        try:
            fs = split_any(rel, text, prof)
        except (JsonError, ValueError) as e:
            invalid.append(f"{rel}: {e}")
            continue
        offset = len(segs)
        for s in fs.segs:
            segs.append({"file": rel, **s})
        files.append({"rel": rel, "offset": offset, "parts": fs.parts, "count": len(fs.segs)})
    # reuse: memory hits and repeated strings never reach a translator
    from_memory, same, first, todo = {}, {}, {}, []
    for gid, s in enumerate(segs):
        en = s["en"]
        if en in first:
            same[str(gid)] = first[en]
            continue
        first[en] = gid
        hit = mem.get(en) if mem is not None else None
        if hit is not None and not check_string(en, hit, prof, s["kind"])[0]:
            from_memory[str(gid)] = hit
        else:
            todo.append({"id": gid, "kind": s["kind"], "en": en})
    chunks, cur, n = [], [], 0
    for item in todo:
        cur.append(item)
        n += len(item["en"])
        if n >= chunk_chars:
            chunks.append(cur); cur, n = [], 0
    if cur:
        chunks.append(cur)
    for ci, c in enumerate(chunks):
        _dump(os.path.join(work, "src", f"chunk{ci:03d}.json"), c)
    if mem is not None:
        mem.save()  # keeps the hand edits that were read back
    meta = {"src": os.path.abspath(src), "profile": prof_src, "suffix": prof.suffix,
            "chunks": len(chunks), "segments": len(segs), "files": len(files),
            "to_translate": len(todo), "chars": sum(len(t["en"]) for t in todo),
            "tm": tm_file if tm else None, "use_tm": bool(use_tm), "tm_entries": len(mem) if mem is not None else 0,
            "tm_hits": len(from_memory), "repeats": len(same), "hand_edits": edits,
            "skipped": skipped, "invalid": invalid}
    _dump(os.path.join(work, "segments.json"), segs)
    _dump(os.path.join(work, "files.json"), files)
    _dump(os.path.join(work, "reuse.json"), {"memory": from_memory, "same": same})
    _dump(os.path.join(work, "meta.json"), meta)
    open(os.path.join(work, "BRIEF.md"), "w", encoding="utf-8").write(build_brief(prof))
    return meta


def _dump(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=0)


def meta(work: str) -> dict:
    return json.load(open(os.path.join(work, "meta.json"), encoding="utf-8"))


def chunk_ids(work: str) -> list[str]:
    return [os.path.basename(p)[5:8] for p in sorted(glob.glob(os.path.join(work, "src", "chunk*.json")))]


def load_out(work: str, c: str) -> dict | None:
    p = os.path.join(work, "out", f"chunk{c}.json")
    if not os.path.exists(p):
        return None
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return None


def check_chunk(work: str, c: str, prof: Profile) -> tuple[dict, dict]:
    """Return ({id: [errors]}, {id: [warnings]}) for one chunk."""
    src = json.load(open(os.path.join(work, "src", f"chunk{c}.json"), encoding="utf-8"))
    out = load_out(work, c)
    if out is None:
        return {"*": ["output file missing or not valid JSON"]}, {}
    errs, warns = {}, {}
    for s in src:
        e, w = check_string(s["en"], out.get(str(s["id"])), prof, s.get("kind", ""))
        if e: errs[str(s["id"])] = e
        if w: warns[str(s["id"])] = w
    extra = set(out) - {str(s["id"]) for s in src}
    if extra:
        errs["*"] = [f"unexpected ids {sorted(extra)[:5]}"]
    return errs, warns


def assemble(work: str, out_dir: str) -> tuple[int, list[str], dict]:
    """Write every file whose translation verifies; returns (written, failed, memory info).

    Every string of a written file goes into the translation memory, unless it was turned off.
    """
    from .memory import Memory, resolve
    m = meta(work)
    prof, _ = load_profile(m["profile"])
    zh = {}
    reuse_p = os.path.join(work, "reuse.json")
    reuse = json.load(open(reuse_p, encoding="utf-8")) if os.path.exists(reuse_p) else {}
    zh.update(reuse.get("memory") or {})
    for c in chunk_ids(work):
        zh.update(load_out(work, c) or {})
    for gid, first in (reuse.get("same") or {}).items():
        if str(first) in zh:
            zh[gid] = zh[str(first)]
    files = json.load(open(os.path.join(work, "files.json"), encoding="utf-8"))
    segs = json.load(open(os.path.join(work, "segments.json"), encoding="utf-8"))
    missing = [i for i in range(len(segs)) if str(i) not in zh]
    if missing:
        raise SystemExit(f"{len(missing)} strings have no translation yet (e.g. ids {missing[:10]}); run check")
    tm_file = resolve(m.get("tm"), out_dir) if m.get("use_tm", True) else None
    mem = Memory(tm_file) if tm_file else None
    before = len(mem) if mem is not None else 0
    written, failed = 0, []
    for f in files:
        fs = FileSegments(f["rel"])
        fs.parts = f["parts"]
        fs.segs = segs[f["offset"]: f["offset"] + f["count"]]
        local = {i: zh[str(f["offset"] + i)] for i in range(f["count"])}
        src_text = open(src_path(m["src"], f["rel"]), encoding="utf-8").read()
        text = render(fs, local)
        problems = verify_any(f["rel"], src_text, text, prof)
        if problems:
            failed.append(f"{f['rel']}: " + "; ".join(problems[:5]))
            continue
        dst = os.path.join(out_dir, out_name(f["rel"], prof.suffix))
        os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
        open(dst, "w", encoding="utf-8").write(text)
        written += 1
        if mem is not None:
            for i, s in enumerate(fs.segs):
                mem.put(s["en"], local[i])
            mem.record_file(dst, src_text, text)
    info = {"path": tm_file, "entries": 0, "added": 0}
    if mem is not None:
        mem.save()
        info.update(entries=len(mem), added=len(mem) - before)
    return written, failed, info


def verify_tree(src: str, out_dir: str, profile: str | None) -> tuple[int, list[str]]:
    prof, _ = load_profile(profile)
    ok, failed = 0, []
    for rel in _list_sources(src, prof):
        dst = os.path.join(out_dir, out_name(rel, prof.suffix))
        if not os.path.exists(dst):
            continue
        problems = verify_any(rel, open(src_path(src, rel), encoding="utf-8").read(),
                              open(dst, encoding="utf-8").read(), prof)
        if problems:
            failed.append(f"{rel}: " + "; ".join(problems[:5]))
        else:
            ok += 1
    return ok, failed


if __name__ == "__main__":  # pragma: no cover
    sys.exit("use: python -m en2zh")
