"""Checks for translated strings. Errors must be fixed; warnings are worth a look."""
from __future__ import annotations

import re
from collections import Counter

from .profile import Profile
from .segment import PH_RE

CJK = re.compile(r"[一-鿿]")

# Characters that exist only in Traditional Chinese. Every entry was checked not to be a form
# shared with Simplified Chinese (e.g. 理, 行, 存, 列 are shared and must never be added here).
TRAD_ONLY = set(
    "們這個來時對說還會從過電國體點資訊裝傳數據實設應範圍與為無並區際層級屬關聯網絡標準選擇處檔記憶"
    "視頻寬負載當執環號連線協議驗證權錯誤碼類參結構陣請輸讀寫開閉啟動態靜發儲刪變換轉顯隱畫圖聲螢觸"
    "鍵盤驅軟統計測試間週緒鎖狀註釋語義於單該後則裡沒將確產給優況係複組題種線歷禮讓議論證鐘頭麼雖嗎"
)


def check_string(en: str, zh, prof: Profile, kind: str = "") -> tuple[list[str], list[str]]:
    errs, warns = [], []
    if not isinstance(zh, str) or not zh.strip():
        return ["missing translation"], warns
    want = Counter(PH_RE.findall(en))
    got = Counter(PH_RE.findall(zh))
    if want != got:
        errs.append(f"placeholders must be exactly {sorted('⟦%s⟧' % k for k in want.elements())}, "
                    f"got {sorted('⟦%s⟧' % k for k in got.elements())}")
    if en.count("`") != zh.count("`"):
        errs.append(f"backtick count {zh.count('`')}, source has {en.count('`')} (do not add or remove backticks)")
    if "\n" in zh and "\n" not in en:
        errs.append("contains a newline")
    if not CJK.search(zh) and zh != en:
        errs.append("no Chinese text (copy the source unchanged if it is only identifiers)")
    if kind.startswith("json:") and (en.count("{"), en.count("}")) != (zh.count("{"), zh.count("}")):
        errs.append("number of { } changed (keep ICU/format syntax unchanged)")
    if CJK.search(zh) and len(en) > 40 and len(zh) < len(en) * 0.15:
        errs.append("suspiciously short; is something dropped?")
    trad = sorted(set(zh) & TRAD_ONLY)
    if trad:
        errs.append("traditional characters " + "".join(trad))
    for marker, required in prof.required.items():
        if marker in en and required not in zh:
            errs.append(f"{marker!r} must become {required!r}")
        if marker in zh:
            errs.append(f"untranslated {marker!r}")
    if prof.forbid_ascii_quote and '"' in zh:
        errs.append("ASCII double quote; use “ ” instead")
    nb_en, nb_zh = en.count("\\"), zh.count("\\")
    if nb_en != nb_zh:
        (errs if prof.strict_backslashes else warns).append(f"backslash count {nb_zh}, source has {nb_en}")
    for g in prof.glossary:
        for bad in g.get("avoid", []) or []:
            if bad in zh:
                warns.append(f"glossary: use {g['zh']!r} for {g['en']!r}, not {bad!r}")
    return errs, warns
