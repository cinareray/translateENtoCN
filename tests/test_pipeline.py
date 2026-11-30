"""End-to-end tests with a fake translator (no network). Run: pytest, or python tests/test_pipeline.py"""
import json
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from en2zh.checks import check_string  # noqa: E402
from en2zh.jsonfile import protect_json, verify_json  # noqa: E402
from en2zh.profile import load_profile  # noqa: E402
from en2zh.verify import split_front_matter  # noqa: E402
from en2zh.work import assemble, check_chunk, chunk_ids, prepare, verify_tree  # noqa: E402

import yaml  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EX = os.path.join(ROOT, "examples", "en")
WORD = re.compile(r"⟦\d+⟧|[A-Za-z][A-Za-z0-9_.()-]*")


def fake_zh(en: str) -> str:
    """Pseudo translation that obeys the rules: placeholders kept, identifiers kept, words -> 译."""
    if not re.search(r"[a-z]{3}", en) and " " not in en.strip():
        return en  # identifier-only label
    s = en.replace("Differences:", "差异：").replace('"', "“")
    s = WORD.sub(lambda m: m.group(0) if m.group(0).startswith("⟦") or re.search(r"[A-Z_.()]", m.group(0)[1:]) else "译", s)
    return s + "。" if not s.endswith("。") else s


def fill(work):
    for c in chunk_ids(work):
        items = json.load(open(os.path.join(work, "src", f"chunk{c}.json"), encoding="utf-8"))
        out = {str(i["id"]): fake_zh(i["en"]) for i in items}
        json.dump(out, open(os.path.join(work, "out", f"chunk{c}.json"), "w", encoding="utf-8"), ensure_ascii=False)


def run(src, profile):
    tmp = tempfile.mkdtemp()
    work, out = os.path.join(tmp, "w"), os.path.join(tmp, "zh")
    m = prepare(src, work, profile, None, False)
    fill(work)
    prof, _ = load_profile(profile)
    for c in chunk_ids(work):
        errs, _ = check_chunk(work, c, prof)
        assert not errs, errs
    n, failed, _ = assemble(work, out)
    assert not failed, failed
    return m, out, n


def test_markdown_guide():
    m, out, n = run(os.path.join(EX, "guide.md"), "markdown")
    assert n == 1
    src = open(os.path.join(EX, "guide.md"), encoding="utf-8").read()
    dst = open(os.path.join(out, "guide.zh-Hans.md"), encoding="utf-8").read()
    # code block, link targets, inline code, HTML comment and untouched front matter survive
    assert "// this comment stays in English" in dst
    assert "](https://example.com/docs/sensor#on \"Sensor docs\")" in dst
    assert "`ohos.permission.ACCELEROMETER`" in dst and "[ref]: https://example.com/reference" in dst
    assert "<!-- internal note, not translated -->" in dst
    a, b = yaml.safe_load(split_front_matter(src)[0]), yaml.safe_load(split_front_matter(dst)[0])
    assert a["author"] == b["author"] and a["tags"] == b["tags"] and a["version"] == b["version"]
    assert a["title"] != b["title"]
    assert "|---|---|---|" in dst and "- [x] " in dst


def test_cards_profile():
    m, out, n = run(os.path.join(EX, "cards"), "api-comparison-cards")
    dst = open(os.path.join(out, "sample-card.zh-Hans.md"), encoding="utf-8").read()
    fm = yaml.safe_load(split_front_matter(dst)[0])
    cells = fm["rows"][0]["cells"]
    assert cells[0]["detail"].startswith("OH_Clock_GetMonotonicTime: ")
    assert "差异：" in cells[1]["detail"] and '"' not in cells[1]["detail"]
    assert [c["api_ref"] for c in cells] == ["harmonyos:clock.h#OH_Clock_GetMonotonicTime",
                                            "QueryPerformanceCounter", "android.os.SystemClock.elapsedRealtimeNanos"]
    assert "## 人工签核" in dst and "· 人工评审者：Example Reviewer 0000" in dst
    assert fm["title_en"].startswith("Clock native APIs")
    ok, failed = verify_tree(os.path.join(EX, "cards"), out, "api-comparison-cards")
    assert ok == 1 and not failed


def test_only_missing_skips_done_files():
    m, out, n = run(os.path.join(EX, "cards"), "api-comparison-cards")
    m2 = prepare(os.path.join(EX, "cards"), os.path.join(tempfile.mkdtemp(), "w"), "api-comparison-cards", out, True)
    assert m2["skipped"] == 1 and m2["segments"] == 0


def test_checker_catches_problems():
    prof, _ = load_profile("api-comparison-cards")
    en = "Call ⟦0⟧ first. Differences: none."
    assert not check_string(en, "先调用 ⟦0⟧。差异：无。", prof)[0]
    assert any("placeholders" in e for e in check_string(en, "先调用。差异：无。", prof)[0])
    assert any("traditional" in e for e in check_string(en, "先調用 ⟦0⟧。差异：無。", prof)[0])
    assert any("差异" in e for e in check_string(en, "先调用 ⟦0⟧。无。", prof)[0])
    assert any("ASCII double quote" in e for e in check_string(en, '先调用 ⟦0⟧ "x"。差异：无。', prof)[0])
    # characters shared by both scripts must not be flagged
    assert not check_string("Handle and manage it.", "处理并管理它，原理一致。", load_profile("markdown")[0])[0]


def test_json_locale_file():
    m, out, n = run(os.path.join(EX, "locales"), "markdown")
    assert n == 1
    src = open(os.path.join(EX, "locales", "app.json"), encoding="utf-8").read()
    dst = open(os.path.join(out, "app.zh-Hans.json"), encoding="utf-8").read()
    a, b = json.loads(src), json.loads(dst)
    # untouched values and the formatting around them stay byte-identical
    for line in ('"$schema": "https://example.com/schemas/messages.json",', '"theme": "dark",',
                 '"locale": "en-US",', '"accent": "#1E90FF",', '"numbers": [1, 2.5, -3e2]',
                 '{"key": "ohos.permission.ACCELEROMETER", "label": '):
        assert line in dst, line
    assert src.count("\n") == dst.count("\n")
    assert a["buttons"][0] == "OK" and b["buttons"][2] != "Try again"
    assert "{name}" in b["app"]["welcome"] and "{{count}}" in b["app"]["unread"]
    assert "%d" in b["app"]["saved"] and "%s" in b["app"]["saved"]
    assert b["app"]["items"].startswith("{count, plural, =0 {") and "} other {#" in b["app"]["items"]
    assert "`ohos sensor --list`" in b["app"]["help"] and b["app"]["link"] == a["app"]["link"]
    assert b["app"]["title"] != a["app"]["title"]
    ok, failed = verify_tree(os.path.join(EX, "locales"), out, "markdown")
    assert ok == 1 and not failed
    prof = load_profile("markdown")[0]
    assert any("value changed" in p for p in verify_json(src, dst.replace('"dark"', '"light"'), prof))
    assert any("placeholders" in p for p in verify_json(src, dst.replace("{name}", "{名字}"), prof))
    assert any("keys differ" in p for p in verify_json(src, dst.replace('"theme"', '"Theme"'), prof))
    assert any("duplicate" in p for p in verify_json(src, dst.replace('"version"', '"id"'), prof))


def test_json_selection_and_mixed_folder():
    assert protect_json("Hi {user}, 50% done")[1] == ["{user}"]
    m, out, n = run(EX, "markdown")
    assert n == 3 and sorted(os.listdir(out)) == [".en2zh-tm.json", "cards", "guide.zh-Hans.md", "locales"]
    assert os.path.exists(os.path.join(out, "locales", "app.zh-Hans.json"))


def test_review_pack_check_and_report():
    from en2zh.pairs import collect_pairs
    from en2zh.review import build_report, check_findings, flags_for, write_pack
    m, out, n = run(EX, "markdown")
    os.remove(os.path.join(out, "guide.zh-Hans.md"))               # one translation missing
    pairs, cov, brief = collect_pairs(EX, out, "markdown")
    assert cov["missing"] == ["guide.zh-Hans.md"] and not cov["unaligned"]
    assert all(p["zh"] for p in pairs)
    card = [p for p in pairs if p["file"].startswith("cards")]
    assert card[0]["where"].startswith("fm:title")
    cp, ccov, _ = collect_pairs(os.path.join(EX, "cards"), run(os.path.join(EX, "cards"), "api-comparison-cards")[1],
                                "api-comparison-cards")
    detail = next(p for p in cp if p["where"].startswith("fm:detail"))
    assert not ccov["unaligned"] and not detail["en"].startswith("OH_Clock_GetMonotonicTime: ")
    assert not detail["zh"].startswith("OH_Clock_GetMonotonicTime: ")   # the kept prefix is not reviewed
    js = [p for p in pairs if p["file"].endswith(".json")]
    assert {"app.welcome", "buttons[0]"} <= {p["where"] for p in js}
    # a hand-edited translation is reported as unpaired, not paired wrongly
    f = os.path.join(out, "cards", "sample-card.zh-Hans.md")
    open(f, "a", encoding="utf-8").write("\nExtra line\n")
    pairs, cov, _ = collect_pairs(EX, out, "markdown")
    assert [u["file"] for u in cov["unaligned"]] == [os.path.join("cards", "sample-card.md")]
    assert flags_for("Returns the time since boot in nanoseconds.", None) == ["missing"]
    assert "same-as-source" in flags_for("Returns the time.", "Returns the time.")
    assert "english-left" in flags_for("Returns the time since boot.", "返回 the time since the boot。")
    assert flags_for("OK", "OK") == [] and flags_for("Neural Network Runtime Kit API", "Neural Network Runtime Kit API") == []
    rw = os.path.join(tempfile.mkdtemp(), "rv")
    c = write_pack(rw, pairs, cov, brief, chunk_chars=10 ** 6)
    assert c["chunks"] == 1 and check_findings(rw, "000") == ["findings file missing"]
    ids = [p["id"] for p in json.load(open(os.path.join(rw, "pairs", "chunk000.json"), encoding="utf-8"))]
    bad = {"reviewed": ids[:-1], "findings": [{"id": ids[0], "severity": "fatal", "type": "omission", "problem": "x"}]}
    json.dump(bad, open(os.path.join(rw, "findings", "chunk000.json"), "w"))
    errs = check_findings(rw, "000")
    assert any("not marked as reviewed" in e for e in errs) and any("severity" in e for e in errs)
    good = {"reviewed": ids, "findings": [{"id": ids[0], "severity": "error", "type": "omission",
                                            "problem": "Second sentence missing.", "suggestion": "……"}]}
    json.dump(good, open(os.path.join(rw, "findings", "chunk000.json"), "w"))
    assert check_findings(rw, "000") == []
    text, stats = build_report(rw)
    assert "ISSUES FOUND" in text and stats["errors"] == 1 and "guide.zh-Hans.md" in text and "Second sentence missing." in text


def test_api_loop_with_stub(monkeypatch=None):
    """translate_work: first pass, then a repair round only for the strings that failed."""
    import en2zh.api as api

    calls = []

    class Stub:
        def __init__(self, *a, **k):
            pass

        def translate(self, brief, items, feedback=""):
            calls.append((len(items), bool(feedback)))
            # first pass: break one string (drop its placeholder); repair pass: answer correctly
            out = {str(i["id"]): fake_zh(i["en"]) for i in items}
            if not feedback:
                bad = next(i for i in items if "⟦0⟧" in i["en"])
                out[str(bad["id"])] = "坏的翻译。"
            return out

    orig = api.Translator
    api.Translator = Stub
    try:
        tmp = tempfile.mkdtemp()
        work = os.path.join(tmp, "w")
        prepare(os.path.join(EX, "guide.md"), work, "markdown", None, False)
        res = api.translate_work(work, workers=2, log=lambda *_: None)
    finally:
        api.Translator = orig
    assert res["remaining"] == []
    assert calls[0][1] is False and calls[1] == (1, True)


def test_translation_memory_reuse_and_hand_edits():
    """Second run reuses the memory; a hand edit of OUT is kept; repeats are sent once."""
    from en2zh.memory import FILE_NAME, Memory
    tmp = tempfile.mkdtemp()
    src, out = os.path.join(tmp, "src"), os.path.join(tmp, "zh")
    os.makedirs(src)
    open(os.path.join(src, "a.md"), "w", encoding="utf-8").write(
        "# Getting started\n\nCall `init()` before use.\n\nCall `init()` before use.\n\nOpen the settings page.\n")
    open(os.path.join(src, "b.json"), "w", encoding="utf-8").write(
        '{"title": "Getting started", "hint": "Call {fn} before use.", "ok": "Open the settings page."}\n')

    def go(**kw):
        work = os.path.join(tempfile.mkdtemp(), "w")
        m = prepare(src, work, "markdown", out, False, **kw)
        fill(work)
        n, failed, tm = assemble(work, out)
        assert not failed, failed
        return m, tm

    m, tm = go()
    assert m["tm_hits"] == 0 and m["repeats"] == 4 and m["to_translate"] == 3   # 7 strings, 3 distinct
    assert tm["path"] == os.path.join(out, FILE_NAME) and tm["entries"] == 3
    assert Memory(tm["path"]).get("Call ⟦0⟧ before use.") == fake_zh("Call ⟦0⟧ before use.")

    # second run: nothing new to translate, output identical
    before = open(os.path.join(out, "a.zh-Hans.md"), encoding="utf-8").read()
    m, tm = go()
    assert m["to_translate"] == 0 and m["chunks"] == 0 and m["tm_hits"] == 3
    assert open(os.path.join(out, "a.zh-Hans.md"), encoding="utf-8").read() == before

    # hand edit in OUT survives the next run and reaches the other file through the memory
    dst = os.path.join(out, "a.zh-Hans.md")
    open(dst, "w", encoding="utf-8").write(before.replace(fake_zh("Open the settings page."), "打开设置页面。"))
    m, tm = go()
    assert m["hand_edits"] and m["to_translate"] == 0
    assert "打开设置页面。" in open(dst, encoding="utf-8").read()
    assert json.load(open(os.path.join(out, "b.zh-Hans.json"), encoding="utf-8"))["ok"] == "打开设置页面。"

    # a changed source string is translated again; unchanged ones still come from the memory
    open(os.path.join(src, "a.md"), "a", encoding="utf-8").write("\nA new paragraph here.\n")
    m, tm = go()
    assert m["to_translate"] == 1 and m["tm_hits"] == 3

    # a memory hit that fails the checks is not reused
    mem = Memory(tm["path"]); mem.put("A new paragraph here.", "新段落 ⟦0⟧。"); mem.save()
    m, _ = go()
    assert m["to_translate"] == 1
    m, _ = go(use_tm=False)
    assert m["tm_hits"] == 0 and m["to_translate"] == 4


def test_tm_import_prune_and_init():
    from en2zh.cli import main
    from en2zh.memory import FILE_NAME, Memory
    m, out, n = run(EX, "markdown")
    tm = os.path.join(tempfile.mkdtemp(), "shared-tm.json")
    assert main(["tm-import", EX, out, "--tm", tm]) == 0
    mem = Memory(tm)
    assert len(mem) > 10 and len(mem.files) == 3
    assert mem.get("Welcome back, ⟦0⟧!") == fake_zh("Welcome back, ⟦0⟧!")
    mem.put("An old sentence nobody uses.", "没人用的旧句子。"); mem.save()
    main(["tm-prune", EX, out, "--tm", tm])
    assert Memory(tm).get("An old sentence nobody uses.") is None and len(Memory(tm)) == len(mem) - 1
    # a fresh run with the shared memory sends nothing
    work = os.path.join(tempfile.mkdtemp(), "w")
    m = prepare(EX, work, "markdown", None, False, tm=tm)
    assert m["to_translate"] == 0 and m["tm_hits"] > 10
    # init copies the skill and the agent; repo copies are the packaged ones
    proj = tempfile.mkdtemp()
    main(["init", proj, "--profile-file", "en2zh.yaml"])
    for rel in (".claude/skills/translate-en-zh/SKILL.md", ".claude/agents/translation-reviewer.md"):
        a = open(os.path.join(proj, rel), encoding="utf-8").read()
        assert a == open(os.path.join(ROOT, rel), encoding="utf-8").read(), rel
    assert load_profile(os.path.join(proj, "en2zh.yaml"))[0].name == "my-project"
    assert not os.path.exists(os.path.join(proj, FILE_NAME))


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
