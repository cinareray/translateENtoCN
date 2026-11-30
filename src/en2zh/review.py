"""Review folder: English/Chinese string pairs for the translation-reviewer agent, and its report.

This module only needs the Python standard library, so it can be copied into other projects
as is (run it as a script: `python3 review.py check RW` / `python3 review.py report RW`).

Layout of a review folder RW:
  RW/BRIEF.md              the rules the translation had to follow
  RW/coverage.json         file counts, missing translations, files that could not be paired
  RW/pairs/chunkNNN.json   [{"id", "file", "where", "en", "zh", "flags"}]
  RW/findings/chunkNNN.json  written by the reviewer: {"reviewed": [ids], "findings": [...]}
  RW/REVIEW.md             the report
"""
from __future__ import annotations

import glob
import json
import os
import random
import re
import sys
from collections import Counter

CJK = re.compile(r"[一-鿿]")
EN_WORD = re.compile(r"\b[A-Za-z][a-z]{2,}\b")
EN_RUN = re.compile(r"(?:\b[A-Za-z][a-z]+\b[ ,]+){3,}\b[A-Za-z][a-z]+\b")
NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?![\w])")
STRIP = re.compile(r"`+[^`]*`+|https?://\S+|⟦\d+⟧|<[^>]+>|\{[^{}]*\}|“[^”]*”|\"[^\"]*\"")

SEVERITIES = ("error", "warning")
TYPES = ("mistranslation", "omission", "addition", "untranslated", "terminology", "identifier", "style", "other")


def flags_for(en: str, zh: str | None) -> list[str]:
    """Cheap automatic hints. They point the reviewer at likely problems; they are not verdicts."""
    if zh is None:
        return ["missing"]
    out = []
    words = EN_WORD.findall(STRIP.sub(" ", en))
    if zh.strip() == en.strip():
        if len(re.findall(r"\b[a-z]{2,}\b", STRIP.sub(" ", en))) >= 2:    # prose, not a name like "Runtime Kit API"
            out.append("same-as-source")
        return out
    if not CJK.search(zh) and words:
        out.append("no-chinese")
    # a run of 4+ English words with at least two lower-case words is prose, not a product name
    if any(len(re.findall(r"\b[a-z]+\b", m.group(0))) >= 2 for m in EN_RUN.finditer(STRIP.sub(" ", zh))):
        out.append("english-left")
    if len(en) > 60 and CJK.search(zh):
        r = len(zh) / len(en)
        if r < 0.15:
            out.append("short")
        elif r > 1.1:
            out.append("long")
    two_in_one = re.compile(r"\b\d+-?in-?\d+\b")     # "2-in-1" is often written 二合一 or 2in1
    miss = Counter(NUMBER.findall(two_in_one.sub(" ", en))) - Counter(NUMBER.findall(two_in_one.sub(" ", zh)))
    if miss:
        out.append("number-missing:" + ",".join(sorted(miss)))
    return out


def write_pack(rw: str, pairs: list[dict], coverage: dict, brief: str, chunk_chars: int = 20000,
               sample: float = 1.0, seed: int = 0) -> dict:
    """pairs: [{"file", "where", "en", "zh"}]; ids and flags are added here."""
    for d in ("pairs", "findings"):
        os.makedirs(os.path.join(rw, d), exist_ok=True)
        if glob.glob(os.path.join(rw, d, "*.json")):
            raise SystemExit(f"{rw}/{d} is not empty; use a new review folder")
    rnd = random.Random(seed)
    kept, flagged = [], 0
    for i, p in enumerate(pairs):
        p = {"id": str(i), **p, "flags": flags_for(p["en"], p.get("zh"))}
        if p["flags"]:
            flagged += 1
        if p["flags"] or sample >= 1 or rnd.random() < sample:
            kept.append(p)
    chunks, cur, n = [], [], 0
    for p in kept:
        cur.append(p)
        n += len(p["en"]) + len(p.get("zh") or "")
        if n >= chunk_chars:
            chunks.append(cur); cur, n = [], 0
    if cur:
        chunks.append(cur)
    for ci, c in enumerate(chunks):
        _dump(os.path.join(rw, "pairs", f"chunk{ci:03d}.json"), c)
    coverage = {**coverage, "pairs": len(pairs), "reviewed_pairs": len(kept), "flagged": flagged,
                "sample": sample, "chunks": len(chunks)}
    _dump(os.path.join(rw, "coverage.json"), coverage)
    with open(os.path.join(rw, "BRIEF.md"), "w", encoding="utf-8") as f:
        f.write(brief)
    return coverage


def _dump(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def chunk_ids(rw: str) -> list[str]:
    return [os.path.basename(p)[5:8] for p in sorted(glob.glob(os.path.join(rw, "pairs", "chunk*.json")))]


def check_findings(rw: str, c: str) -> list[str]:
    """Problems with the reviewer's output for one chunk (empty list = OK)."""
    ids = [p["id"] for p in _load(os.path.join(rw, "pairs", f"chunk{c}.json"))]
    path = os.path.join(rw, "findings", f"chunk{c}.json")
    if not os.path.exists(path):
        return ["findings file missing"]
    try:
        f = _load(path)
    except ValueError as e:
        return [f"not valid JSON: {e}"]
    if not isinstance(f, dict) or not isinstance(f.get("reviewed"), list) or not isinstance(f.get("findings"), list):
        return ['must be {"reviewed": [ids], "findings": [...]}']
    errs = []
    reviewed = {str(x) for x in f["reviewed"]}
    missing = [i for i in ids if i not in reviewed]
    if missing:
        errs.append(f"{len(missing)} pairs not marked as reviewed, e.g. {missing[:8]}")
    for k, x in enumerate(f["findings"]):
        if not isinstance(x, dict):
            errs.append(f"finding {k} is not an object"); continue
        if str(x.get("id")) not in ids:
            errs.append(f"finding {k}: unknown id {x.get('id')!r}")
        if x.get("severity") not in SEVERITIES:
            errs.append(f"finding {k}: severity must be one of {SEVERITIES}")
        if x.get("type") not in TYPES:
            errs.append(f"finding {k}: type must be one of {TYPES}")
        if not str(x.get("problem", "")).strip():
            errs.append(f"finding {k}: problem is empty")
    return errs


def _cell(s, n=160):
    s = str(s or "").replace("\n", " ").replace("|", "\\|")
    return s if len(s) <= n else s[: n - 1] + "…"


def build_report(rw: str, title: str = "Translation review") -> tuple[str, dict]:
    cov = _load(os.path.join(rw, "coverage.json"))
    pairs, findings, not_done = {}, [], []
    for c in chunk_ids(rw):
        for p in _load(os.path.join(rw, "pairs", f"chunk{c}.json")):
            pairs[p["id"]] = p
        if check_findings(rw, c):
            not_done.append(c)
            continue
        for x in _load(os.path.join(rw, "findings", f"chunk{c}.json"))["findings"]:
            findings.append({**x, "id": str(x["id"])})
    errors = [x for x in findings if x["severity"] == "error"]
    warnings = [x for x in findings if x["severity"] == "warning"]
    files_hit = Counter(pairs[x["id"]]["file"] for x in findings)
    stats = {"errors": len(errors), "warnings": len(warnings), "files_with_findings": len(files_hit),
             "missing_files": len(cov.get("missing", [])), "unaligned": len(cov.get("unaligned", [])),
             "chunks_not_reviewed": not_done}
    verdict = "PASS" if not errors and not cov.get("missing") and not cov.get("unaligned") and not not_done else "ISSUES FOUND"
    L = [f"# {title}", ""]
    L += [f"**Result: {verdict}**", ""]
    L += ["| | |", "|---|---|",
          f"| Source | `{cov.get('src', '')}` |", f"| Translation | `{cov.get('out', '')}` |",
          f"| Source files | {cov.get('files_src', 0)} |", f"| Translated files found | {cov.get('files_out', 0)} |",
          f"| Missing translations (files) | {len(cov.get('missing', []))} |",
          f"| Files that could not be paired | {len(cov.get('unaligned', []))} |",
          f"| String pairs | {cov.get('pairs', 0)} (reviewed: {cov.get('reviewed_pairs', 0)}"
          + (f", sample {cov.get('sample')} plus every flagged pair" if cov.get("sample", 1) < 1 else "") + ") |",
          f"| Automatically flagged pairs | {cov.get('flagged', 0)} |",
          f"| Errors / warnings | {len(errors)} / {len(warnings)} |", ""]
    if not_done:
        L += [f"> Chunks without a valid review: {' '.join(not_done)}. Their findings are not in this report.", ""]
    if cov.get("missing"):
        L += ["## Missing translations", ""] + [f"- `{m}`" for m in cov["missing"]] + [""]
    if cov.get("unaligned"):
        L += ["## Files that could not be paired string by string", "",
              "The translated file's structure differs from what the tool produces (edited by hand, or broken). Review these whole files.", ""]
        L += [f"- `{u['file']}`: {u['reason']}" for u in cov["unaligned"]] + [""]
    if cov.get("extra"):
        L += ["## Translated files without a source", ""] + [f"- `{e}`" for e in cov["extra"]] + [""]
    for name, group in (("Errors", errors), ("Warnings", warnings)):
        if not group:
            continue
        L += [f"## {name}", "", "| File | Where | Type | Problem | English | Chinese | Suggestion |",
              "|---|---|---|---|---|---|---|"]
        for x in sorted(group, key=lambda x: (pairs[x["id"]]["file"], int(x["id"]))):
            p = pairs[x["id"]]
            L.append(f"| `{_cell(p['file'], 80)}` | `{_cell(p['where'], 60)}` | {x['type']} | {_cell(x['problem'], 300)} | "
                     f"{_cell(p['en'])} | {_cell(p.get('zh'))} | {_cell(x.get('suggestion', ''), 300)} |")
        L.append("")
    if files_hit:
        L += ["## Files with the most findings", ""] + [f"- `{f}`: {n}" for f, n in files_hit.most_common(15)] + [""]
    flagged_ok = [p for p in pairs.values() if p["flags"] and p["id"] not in {x["id"] for x in findings}]
    if flagged_ok:
        L += [f"Automatic flags the reviewer judged fine: {len(flagged_ok)} pairs "
              f"({', '.join(f'{k} {v}' for k, v in Counter(f.split(':')[0] for p in flagged_ok for f in p['flags']).most_common())}).", ""]
    return "\n".join(L), stats


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="review.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("check"); s.add_argument("rw"); s.add_argument("chunks", nargs="*")
    s = sub.add_parser("report"); s.add_argument("rw"); s.add_argument("--report"); s.add_argument("--title", default="Translation review")
    a = ap.parse_args(argv)
    return cmd_check(a.rw, a.chunks) if a.cmd == "check" else cmd_report(a.rw, a.report, a.title)


def cmd_check(rw, chunks):
    ids = chunk_ids(rw) if chunks in ([], ["all"]) else chunks
    bad = 0
    for c in ids:
        for e in check_findings(rw, c):
            bad += 1
            print(f"ERROR {c}: {e}")
    print("OK " + " ".join(ids) if not bad else f"{bad} problems")
    return 1 if bad else 0


def cmd_report(rw, report=None, title="Translation review"):
    text, stats = build_report(rw, title)
    paths = [os.path.join(rw, "REVIEW.md")] + ([report] if report else [])
    for p in paths:
        os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    print(f"{stats['errors']} errors, {stats['warnings']} warnings in {stats['files_with_findings']} files; "
          f"{stats['missing_files']} missing, {stats['unaligned']} unpaired"
          + (f"; chunks not reviewed: {' '.join(stats['chunks_not_reviewed'])}" if stats["chunks_not_reviewed"] else ""))
    print("report: " + " and ".join(paths))
    return 0


if __name__ == "__main__":
    sys.exit(main())
