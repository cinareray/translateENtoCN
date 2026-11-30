"""Translation profiles: which parts of a file are translated and which extra rules apply."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from importlib import resources

import yaml


DEFAULT_INCLUDE = ["*.md", "*.markdown", "*.json"]
DEFAULT_EXCLUDE = ["package.json", "package-lock.json", "tsconfig*.json", "jsconfig*.json", "composer.json",
                   "*.schema.json", ".*.json"]
DEFAULT_JSON_SKIP = ["$schema", "$ref", "$id", "id", "url", "href", "src", "icon", "image", "path", "version"]


@dataclass
class LiteralLine:
    pattern: re.Pattern
    replace: str


@dataclass
class Profile:
    name: str
    description: str = ""
    suffix: str = ".zh-Hans.md"
    # front matter keys whose string values are translated (any depth, matched by key name)
    fm_translate: list[str] = field(default_factory=lambda: ["title", "description", "summary"])
    # key -> regex whose match at the start of the value is kept untranslated (e.g. "ApiName: ")
    fm_keep_prefix: dict[str, re.Pattern] = field(default_factory=dict)
    translate_body: bool = True
    # body lines rewritten by regex and never sent for translation (e.g. fixed headings)
    literal_lines: list[LiteralLine] = field(default_factory=list)
    # body lines kept exactly as they are
    skip_lines: list[re.Pattern] = field(default_factory=list)
    # English marker -> required Chinese form, e.g. "Differences:" -> "差异："
    required: dict[str, str] = field(default_factory=dict)
    forbid_ascii_quote: bool = False
    strict_backslashes: bool = False
    # JSON: key names whose string values are translated (empty = every string value)
    json_translate_keys: list[str] = field(default_factory=list)
    # JSON: key names whose values are never translated
    json_skip_keys: list[str] = field(default_factory=list)
    # JSON: leave values that look like code (URLs, paths, ids, enum words, locale codes) unchanged
    json_skip_identifiers: bool = True
    # file name globs picked up when the source is a folder, and globs left out
    include: list[str] = field(default_factory=lambda: list(DEFAULT_INCLUDE))
    exclude: list[str] = field(default_factory=lambda: list(DEFAULT_EXCLUDE))
    rules: str = ""          # extra translator rules (Markdown)
    glossary: list[dict] = field(default_factory=list)


def _builtin_dir():
    return resources.files("en2zh") / "profiles"


def builtin_profiles() -> list[str]:
    return sorted(p.name[:-5] for p in _builtin_dir().iterdir() if p.name.endswith(".yaml"))


def load_glossary() -> list[dict]:
    text = (resources.files("en2zh") / "glossary.yaml").read_text(encoding="utf-8")
    return yaml.safe_load(text) or []


def load_profile(name_or_path: str | None) -> tuple[Profile, str]:
    """Return (profile, resolved_source). Accepts a built-in name or a path to a YAML file."""
    name_or_path = name_or_path or "markdown"
    if os.path.exists(name_or_path):
        text = open(name_or_path, encoding="utf-8").read()
        source = os.path.abspath(name_or_path)
    else:
        f = _builtin_dir() / f"{name_or_path}.yaml"
        if not f.is_file():
            raise SystemExit(f"unknown profile {name_or_path!r}; built-in: {', '.join(builtin_profiles())}")
        text = f.read_text(encoding="utf-8")
        source = name_or_path
    raw = yaml.safe_load(text) or {}
    fm = raw.get("front_matter", {}) or {}
    body = raw.get("body", {}) or {}
    js = raw.get("json", {}) or {}
    files = raw.get("files", {}) or {}
    prof = Profile(
        name=raw.get("name", os.path.basename(str(name_or_path)).rsplit(".", 1)[0]),
        description=raw.get("description", ""),
        suffix=raw.get("suffix", ".zh-Hans.md"),
        fm_translate=list(fm.get("translate", ["title", "description", "summary"])),
        fm_keep_prefix={k: re.compile(v) for k, v in (fm.get("keep_prefix") or {}).items()},
        translate_body=bool(body.get("translate", True)),
        literal_lines=[LiteralLine(re.compile(x["match"]), x.get("replace", r"\g<0>"))
                       for x in body.get("literal_lines", []) or []],
        skip_lines=[re.compile(x) for x in body.get("skip_lines", []) or []],
        required=dict(raw.get("required", {}) or {}),
        forbid_ascii_quote=bool(raw.get("forbid_ascii_quote", False)),
        strict_backslashes=bool(raw.get("strict_backslashes", False)),
        json_translate_keys=list(js.get("translate_keys", []) or []),
        json_skip_keys=list(js.get("skip_keys", DEFAULT_JSON_SKIP) or []),
        json_skip_identifiers=bool(js.get("skip_identifiers", True)),
        include=list(files.get("include", DEFAULT_INCLUDE) or []),
        exclude=list(files.get("exclude", DEFAULT_EXCLUDE) or []),
        rules=raw.get("rules", "") or "",
    )
    glossary = load_glossary()
    if raw.get("glossary"):
        glossary = glossary + list(raw["glossary"])
    prof.glossary = glossary
    return prof, source
