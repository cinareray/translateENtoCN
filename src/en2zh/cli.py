"""Command line: en2zh <command> ...  (run `en2zh -h`)."""
from __future__ import annotations

import argparse
import os
import sys
import tempfile

from . import __version__
from .profile import builtin_profiles, load_profile
from .work import assemble, check_chunk, chunk_ids, meta, prepare, verify_tree


def _print_meta(m):
    for bad in m.get("invalid") or []:
        print(f"skipped (not valid JSON): {bad}")
    for e in m.get("hand_edits") or []:
        print(f"hand edit kept in the translation memory: {e}")
    print(f"{m['files']} files, {m['segments']} strings"
          + (f", {m['skipped']} files skipped (already translated)" if m.get("skipped") else ""))
    if m.get("use_tm", True) and (m.get("tm_entries") or m.get("tm_hits")):
        print(f"translation memory: {m['tm_hits']} strings reused ({m['tm_entries']} entries)")
    if m.get("repeats"):
        print(f"repeated strings translated once: {m['repeats']}")
    print(f"to translate: {m['to_translate']} strings, {m['chars']} chars, {m['chunks']} chunks")


def _print_assemble(n, failed, tm, out):
    for f in failed:
        print("FAIL", f)
    print(f"{n} files written to {out}, {len(failed)} failed (not written)")
    if tm.get("path"):
        print(f"translation memory: {tm['entries']} entries (+{tm['added']}) in {tm['path']}")


def cmd_prepare(a):
    m = prepare(a.src, a.work, a.profile, a.out, a.only_missing, a.chunk_chars, a.tm, not a.no_tm)
    _print_meta(m)
    print(f"translator rules: {os.path.join(a.work, 'BRIEF.md')}")


def cmd_check(a):
    prof, _ = load_profile(meta(a.work)["profile"])
    ids = chunk_ids(a.work) if a.chunks in ([], ["all"]) else a.chunks
    bad = 0
    for c in ids:
        errs, warns = check_chunk(a.work, c, prof)
        for k, v in errs.items():
            bad += 1
            print(f"ERROR {c}/{k}: {'; '.join(v)}")
        if a.warnings:
            for k, v in warns.items():
                print(f"warn  {c}/{k}: {'; '.join(v)}")
    print("OK " + " ".join(ids) if not bad else f"{bad} strings need fixing")
    return 1 if bad else 0


def cmd_assemble(a):
    n, failed, tm = assemble(a.work, a.out)
    _print_assemble(n, failed, tm, a.out)
    return 1 if failed else 0


def cmd_verify(a):
    ok, failed = verify_tree(a.src, a.out, a.profile)
    for f in failed:
        print("FAIL", f)
    print(f"{ok} OK, {len(failed)} FAIL")
    return 1 if failed else 0


def cmd_translate(a):
    from .api import translate_work
    work = a.work or tempfile.mkdtemp(prefix="en2zh-")
    if not os.path.exists(os.path.join(work, "meta.json")):
        m = prepare(a.src, work, a.profile, a.out, a.only_missing, a.chunk_chars, a.tm, not a.no_tm)
        _print_meta(m)
        if not m["files"]:
            print("nothing to translate"); return 0
    print(f"work folder: {work}")
    res = translate_work(work, a.model, a.effort, a.workers, a.rounds, not a.no_fallback)
    if res["remaining"]:
        print(f"chunks still failing checks: {' '.join(res['remaining'])}; "
              f"inspect with: en2zh check {work} --warnings, fix, then en2zh assemble {work} {a.out}")
        return 1
    n, failed, tm = assemble(work, a.out)
    _print_assemble(n, failed, tm, a.out)
    return 1 if failed else 0


def cmd_review_prepare(a):
    from .pairs import collect_pairs
    from .review import write_pack
    pairs, cov, brief = collect_pairs(a.src, a.out, a.profile)
    c = write_pack(a.rw, pairs, cov, brief, a.chunk_chars, a.sample)
    print(f"{c['files_src']} source files, {c['files_out']} translated, {len(c['missing'])} missing, "
          f"{len(c['unaligned'])} could not be paired")
    print(f"{c['pairs']} string pairs, {c['flagged']} flagged automatically, {c['reviewed_pairs']} to review "
          f"in {c['chunks']} chunks: {os.path.join(a.rw, 'pairs')}")
    for u in c["unaligned"][:10]:
        print(f"unpaired {u['file']}: {u['reason']}")


def cmd_review_check(a):
    from .review import cmd_check
    return cmd_check(a.rw, a.chunks)


def cmd_review_report(a):
    from .review import cmd_report
    return cmd_report(a.rw, a.report, a.title)


def _memory(a):
    from .memory import Memory, resolve
    path = resolve(a.tm, a.out)
    if not path:
        raise SystemExit("give OUT or --tm PATH")
    return Memory(path)


def cmd_tm_import(a):
    from .memory import learn_file
    from .work import _list_sources, out_name, src_path
    prof, _ = load_profile(a.profile)
    mem = _memory(a)
    before, files, strings, bad = len(mem), 0, 0, []
    for rel in _list_sources(a.src, prof):
        dst = os.path.join(a.out, out_name(rel, prof.suffix))
        if not os.path.exists(dst):
            continue
        try:
            strings += learn_file(mem, rel, open(src_path(a.src, rel), encoding="utf-8").read(), dst, prof)
            files += 1
        except Exception as e:
            bad.append(f"{rel}: {str(e)[:120]}")
    mem.save()
    for b in bad:
        print(f"not imported (does not pair with its source): {b}")
    print(f"{files} files, {strings} strings read; memory: {len(mem)} entries (+{len(mem) - before}) in {mem.path}")
    return 1 if bad else 0


def cmd_tm_prune(a):
    from .work import _list_sources, out_name, split_any, src_path
    prof, _ = load_profile(a.profile)
    mem = _memory(a)
    used, dsts = set(), set()
    for rel in _list_sources(a.src, prof):
        dsts.add(mem._key(os.path.join(a.out, out_name(rel, prof.suffix))))
        try:
            used.update(s["en"] for s in split_any(rel, open(src_path(a.src, rel), encoding="utf-8").read(), prof).segs)
        except ValueError:
            pass
    drop = [k for k in mem.entries if k not in used]
    for k in drop:
        del mem.entries[k]
    gone = [k for k in mem.files if k in dsts and not os.path.exists(os.path.join(os.path.dirname(mem.path), k))]
    for k in gone:
        del mem.files[k]
    mem.changed = bool(drop or gone)
    if not a.dry_run:
        mem.save()
    print(f"{len(drop)} entries {'would be ' if a.dry_run else ''}removed, {len(mem)} kept in {mem.path}")


def cmd_tm_stats(a):
    mem = _memory(a)
    if not os.path.exists(mem.path):
        print(f"no translation memory at {mem.path}"); return 1
    chars = sum(len(k) for k in mem.entries)
    print(f"{mem.path}: {len(mem)} entries ({chars} English chars), {len(mem.files)} files recorded")


def cmd_init(a):
    from importlib import resources
    base = resources.files("en2zh") / "claude"
    items = [("skills/translate-en-zh/SKILL.md", ".claude/skills/translate-en-zh/SKILL.md"),
             ("agents/translation-reviewer.md", ".claude/agents/translation-reviewer.md")]
    if a.profile_file:
        items.append((None, a.profile_file))
    for res, rel in items:
        dst = os.path.join(a.dir, rel)
        if os.path.exists(dst) and not a.force:
            print(f"exists, kept (use --force to overwrite): {dst}"); continue
        text = (resources.files("en2zh") / "profiles" / "markdown.yaml").read_text(encoding="utf-8") \
            if res is None else (base / res).read_text(encoding="utf-8")
        if res is None:
            text = text.replace("name: markdown", "name: my-project", 1)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        open(dst, "w", encoding="utf-8").write(text)
        print(f"wrote {dst}")
    print("Claude Code in that project now has /translate-en-zh and the translation-reviewer agent.")


def cmd_profiles(a):
    for name in builtin_profiles():
        prof, _ = load_profile(name)
        print(f"{name:20} {prof.description}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="en2zh", description="Translate English Markdown (with YAML front matter) and JSON files to Simplified Chinese (zh-Hans), with a translation memory.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    def common_src(sp):
        sp.add_argument("--profile", help=f"built-in ({', '.join(builtin_profiles())}) or path to a YAML profile")
        sp.add_argument("--only-missing", action="store_true", help="skip files that already have a translation in OUT")
        sp.add_argument("--chunk-chars", type=int, default=25000)
        sp.add_argument("--tm", help="translation memory file (default: OUT/.en2zh-tm.json)")
        sp.add_argument("--no-tm", action="store_true", help="do not read or write a translation memory")

    sp = sub.add_parser("prepare", help="split files into chunks for translators")
    sp.add_argument("src", help="a .md or .json file, or a folder (searched recursively)")
    sp.add_argument("work", help="new, empty work folder")
    sp.add_argument("--out", help="output folder (needed for --only-missing; holds the default translation memory)")
    common_src(sp); sp.set_defaults(fn=cmd_prepare)

    sp = sub.add_parser("check", help="check translated chunks")
    sp.add_argument("work"); sp.add_argument("chunks", nargs="*", help="chunk numbers like 000 001, or all (default)")
    sp.add_argument("--warnings", action="store_true"); sp.set_defaults(fn=cmd_check)

    sp = sub.add_parser("assemble", help="write translated files (each is verified first)")
    sp.add_argument("work"); sp.add_argument("out"); sp.set_defaults(fn=cmd_assemble)

    sp = sub.add_parser("verify", help="verify every translated file in OUT against SRC")
    sp.add_argument("src"); sp.add_argument("out"); sp.add_argument("--profile"); sp.set_defaults(fn=cmd_verify)

    sp = sub.add_parser("translate", help="end to end with the Claude API (needs ANTHROPIC_API_KEY)")
    sp.add_argument("src"); sp.add_argument("out")
    sp.add_argument("--work", help="work folder to create or resume (default: a temp folder)")
    sp.add_argument("--model", default="claude-opus-5-5", help="e.g. claude-sonnet-5-5 for lower cost")
    sp.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
    sp.add_argument("--workers", type=int, default=4, help="parallel requests")
    sp.add_argument("--rounds", type=int, default=2, help="repair rounds for strings that fail checks")
    sp.add_argument("--no-fallback", action="store_true", help="disable server-side refusal fallback")
    common_src(sp); sp.set_defaults(fn=cmd_translate)

    sp = sub.add_parser("review-prepare", help="pair source and translated strings for the translation-reviewer agent")
    sp.add_argument("src"); sp.add_argument("out"); sp.add_argument("rw", help="new, empty review folder")
    sp.add_argument("--profile")
    sp.add_argument("--sample", type=float, default=1.0,
                    help="review this fraction of the pairs (every automatically flagged pair is always included)")
    sp.add_argument("--chunk-chars", type=int, default=20000); sp.set_defaults(fn=cmd_review_prepare)

    sp = sub.add_parser("review-check", help="check the reviewer's findings files")
    sp.add_argument("rw"); sp.add_argument("chunks", nargs="*"); sp.set_defaults(fn=cmd_review_check)

    sp = sub.add_parser("review-report", help="write REVIEW.md from the findings")
    sp.add_argument("rw"); sp.add_argument("--report", help="also write the report to this path")
    sp.add_argument("--title", default="Translation review"); sp.set_defaults(fn=cmd_review_report)

    def tm_loc(sp):
        sp.add_argument("--tm", help="translation memory file (default: OUT/.en2zh-tm.json)")

    sp = sub.add_parser("tm-import", help="fill the translation memory from existing translations in OUT")
    sp.add_argument("src"); sp.add_argument("out"); sp.add_argument("--profile"); tm_loc(sp)
    sp.set_defaults(fn=cmd_tm_import)

    sp = sub.add_parser("tm-prune", help="drop memory entries that no current source string uses")
    sp.add_argument("src"); sp.add_argument("out"); sp.add_argument("--profile"); tm_loc(sp)
    sp.add_argument("--dry-run", action="store_true"); sp.set_defaults(fn=cmd_tm_prune)

    sp = sub.add_parser("tm-stats", help="show the size of a translation memory")
    sp.add_argument("out", nargs="?"); tm_loc(sp); sp.set_defaults(fn=cmd_tm_stats)

    sp = sub.add_parser("init", help="add the /translate-en-zh skill and reviewer agent to another project")
    sp.add_argument("dir", nargs="?", default=".", help="project root (default: current folder)")
    sp.add_argument("--profile-file", help="also write a starter profile, e.g. en2zh.yaml")
    sp.add_argument("--force", action="store_true", help="overwrite existing files")
    sp.set_defaults(fn=cmd_init)

    sp = sub.add_parser("profiles", help="list built-in profiles"); sp.set_defaults(fn=cmd_profiles)

    a = p.parse_args(argv)
    return a.fn(a) or 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
