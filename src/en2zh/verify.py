"""Compare a translated file with its English source: what must not change, did not change."""
from __future__ import annotations

import re
from collections import Counter

import yaml

from .checks import TRAD_ONLY
from .profile import Profile


class StrictLoader(yaml.SafeLoader):
    pass


def _no_dup(loader, node, deep=False):
    keys = [loader.construct_object(k, deep=deep) for k, _ in node.value]
    if len(keys) != len(set(keys)):
        raise yaml.YAMLError("duplicate key")
    return loader.construct_mapping(node, deep)


StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _no_dup)


def split_front_matter(text: str):
    if text.startswith("---\n"):
        lines = text.split("\n")
        try:
            end = lines.index("---", 1)
        except ValueError:
            return None, text
        return "\n".join(lines[1:end]), "\n".join(lines[end + 1:])
    return None, text


def _compare(a, b, path, translatable, problems):
    if isinstance(a, dict):
        if not isinstance(b, dict) or list(a) != list(b):
            problems.append(f"front matter keys differ at {path or '/'}")
            return
        for k in a:
            _compare(a[k], b[k], f"{path}/{k}", translatable, problems)
    elif isinstance(a, list):
        if not isinstance(b, list) or len(a) != len(b):
            problems.append(f"front matter list length differs at {path}")
            return
        for i, (x, y) in enumerate(zip(a, b)):
            _compare(x, y, f"{path}[{i}]", translatable, problems)
    else:
        key = path.rsplit("/", 1)[-1]
        if key in translatable and isinstance(a, str) and isinstance(b, str):
            return
        if a != b:
            problems.append(f"front matter value changed at {path}")


FENCE_BLOCK = re.compile(r"^\s*(```|~~~).*?^\s*\1", re.S | re.M)
INLINE_CODE = re.compile(r"(`+)(.+?)\1")
LINK_TARGET = re.compile(r"\]\(([^)\s]*)")
HEADING = re.compile(r"^\s{0,3}(#{1,6})\s", re.M)


def verify_pair(src: str, dst: str, prof: Profile) -> list[str]:
    problems: list[str] = []
    sfm, sbody = split_front_matter(src)
    dfm, dbody = split_front_matter(dst)
    if (sfm is None) != (dfm is None):
        return ["front matter missing or added"]
    if sfm is not None:
        try:
            a = yaml.load(sfm, StrictLoader)
        except yaml.YAMLError as e:
            return [f"source front matter does not parse: {e}"]
        try:
            b = yaml.load(dfm, StrictLoader)
        except yaml.YAMLError as e:
            return [f"translated front matter does not parse: {str(e)[:200]}"]
        _compare(a, b, "", set(prof.fm_translate), problems)
        if prof.fm_keep_prefix and isinstance(a, dict):
            _check_prefixes(a, b, prof, problems)
    if [m.group(0) for m in FENCE_BLOCK.finditer(sbody)] != [m.group(0) for m in FENCE_BLOCK.finditer(dbody)]:
        problems.append("code blocks changed")
    s_txt, d_txt = FENCE_BLOCK.sub("", src), FENCE_BLOCK.sub("", dst)
    if s_txt.count("`") != d_txt.count("`"):
        problems.append("number of backticks changed")
    s_spans = [m.group(2) for m in INLINE_CODE.finditer(s_txt)]
    # Only compare spans when the source pairs cleanly into code-like spans. With a stray backtick,
    # pairing shifts onto prose that is (correctly) translated, so the count check above must do.
    if s_txt.count("`") % 2 == 0 and all(len(x) <= 80 and ". " not in x for x in s_spans):
        if Counter(s_spans) != Counter(m.group(2) for m in INLINE_CODE.finditer(d_txt)):
            problems.append("inline code changed")
    if Counter(LINK_TARGET.findall(src)) != Counter(LINK_TARGET.findall(dst)):
        problems.append("link targets changed")
    if HEADING.findall(sbody) != HEADING.findall(dbody):
        problems.append("heading structure changed")
    trad = sorted(set(dst) & TRAD_ONLY)
    if trad:
        problems.append("traditional characters " + "".join(trad))
    return problems


def _check_prefixes(a, b, prof: Profile, problems):
    def walk(x, y):
        if isinstance(x, dict) and isinstance(y, dict):
            for k in x:
                rx = prof.fm_keep_prefix.get(k)
                if rx and isinstance(x[k], str) and isinstance(y.get(k), str):
                    m = rx.match(x[k])
                    if m and not y[k].startswith(m.group(0)):
                        problems.append(f"kept prefix of {k!r} changed ({m.group(0)[:60]!r})")
                walk(x[k], y.get(k))
        elif isinstance(x, list) and isinstance(y, list):
            for p, q in zip(x, y):
                walk(p, q)
    walk(a, b)
