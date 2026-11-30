# translateENtoCN (`en2zh`)

A general-purpose tool that translates English **Markdown** (including YAML front matter) and **JSON** files (for example i18n locale files) into **Simplified Chinese (zh-Hans, mainland terminology)** with Claude. It can be used in any project. Everything that is not prose stays byte-identical: code, links, identifiers, format placeholders, YAML/JSON keys and untouched values. A **translation memory** reuses earlier translations, so a re-run only pays for new or changed strings.

The tool does not translate anything itself. It splits files into strings, reuses what the memory already knows, has Claude translate the rest under strict rules, checks every string, puts the translations back and verifies each file before writing it.

```
SRC/*.md|*.json ──prepare──▶ memory hits ─────────────────────────────────────┐
                    │                                                         ▼
                    └──▶ work/src/chunkNNN.json ──translate──▶ work/out/ ──check──▶ assemble + verify ──▶ OUT/*.zh-Hans.md|*.zh-Hans.json
                                                                                         │
                                                                     OUT/.en2zh-tm.json ◀┘ (memory updated)
```

## Why use it: strengths

- **Strict verification, not just "ask the model".** Every string is checked: placeholders, backticks and ICU braces are counted, Traditional characters are rejected, and profile rules are enforced. Every file is verified before it is written: front matter key tree, code blocks, inline code, link targets, heading levels, and JSON keys, order, types and untouched values. A file that fails is not written. Most AI translators write whatever the model returns.
- **Structure is byte-identical.** Code, links, URLs, HTML, `{name}` / `%s` / `{{count}}` placeholders and ICU syntax are replaced by `⟦0⟧` tokens before translation and restored afterwards, so the model cannot damage them. Only translated JSON strings are rewritten in place; indentation, escapes and key order stay as they were.
- **Translation memory with safe reuse.** Verified translations are stored in a plain JSON file next to the output. A memory hit is reused only if it still passes the checks. Strings repeated within a run are translated once. Hand edits in OUT are read back into the memory instead of being overwritten.
- **Mainland Simplified Chinese only, done well.** A curated list of Traditional-only characters, a glossary that warns on Taiwan/Hong Kong terms (`物件`, `支援`, `资讯`, ...) and rules for mainland UI wording (`确定`, `取消`, `设置`). It does not try to be a 40-language platform.
- **Independent review.** A separate reviewer agent reads every English/Chinese pair and writes a PASS / ISSUES FOUND report with suggested fixes. It also works on translations made earlier or elsewhere.
- **Profiles for your content.** YAML profiles choose which front matter keys and JSON keys are translated, keep code prefixes, rewrite fixed lines and add rules and glossary terms. One example is the HarmonyOS API comparison card format.
- **Light and local.** It is a Python CLI with one dependency (PyYAML). There is no server, account or subscription. It runs in Claude Code with parallel subagents and no API key, or unattended with the Claude API in CI. Sources are never modified.

## Compared with other tools

| | en2zh | Localization platforms (Crowdin, Lokalise, Phrase, Transifex, Weblate) | AI localization CLIs (Lingo.dev, GPT/Claude i18n scripts and GitHub Actions) | Structure-aware classic tools (po4a, DeepL API with tag handling) |
|---|---|---|---|---|
| Translator | Claude (subagents or API) | Human translators + machine translation | An LLM | Human via gettext / DeepL engine |
| Target languages | zh-Hans only | Dozens | Many | Many |
| Formats | Markdown + front matter, JSON | Very many | Mostly JSON/YAML i18n, some Markdown | po4a: many doc formats; DeepL: text/HTML/XML |
| Code/placeholder protection | Placeholders swapped out, then every file verified; failing files not written | Placeholder highlighting and QA checks | Varies; often relies on the prompt | Good (structure-based) |
| Translation memory | Exact-match JSON file in the repo, safe reuse, keeps hand edits | Full TM with fuzzy matching, shared across projects | Usually a lock/cache file of changed strings | po4a: gettext `.po` files |
| Mainland Chinese checks | Traditional-character and Taiwan/HK-term checks, glossary | Glossary/term base (you maintain it) | Rarely | No |
| Review | Reviewer agent + report | Human review workflow, web UI | Rarely | Human |
| Cost / setup | Free tool; you pay Claude usage | Subscription, project setup | Free or paid service | Free / per-character API |
| Best for | Docs and UI text that one team keeps translating into Chinese, in a git repo or CI | Products localized into many languages with translators | Fast multi-language app i18n | Classic doc translation with human translators |

This comparison is based on the tools' general, publicly described features. It may not cover every plan or version.

**When to choose something else:** use a localization platform when you need many target languages, a web UI for human translators, or fuzzy matching across a large organization. Building that into en2zh would mean reinventing those platforms.

## Two ways to run it

| | Claude Code skill | Claude API CLI |
|---|---|---|
| Who translates | Claude Code subagents, in parallel | Claude Messages API, in parallel requests |
| Needs | Claude Code | `ANTHROPIC_API_KEY` (or `ant auth login`), `pip install 'en2zh[api]'` |
| Good for | Interactive work, review as you go | Unattended runs, CI, pipelines |
| Start | `/translate-en-zh docs/` | `en2zh translate docs/ docs-zh/` |

## Which model is used at which stage, and why

| Stage | What it does | Model |
|---|---|---|
| `prepare`, translation memory, `check`, `assemble`, `verify`, `review-prepare` / `review-check` / `review-report` | Split files, reuse the memory, check strings, rebuild and verify files, build the review pack and report | **No LLM.** Deterministic Python code |
| Orchestration (Claude Code mode) | Runs the `/translate-en-zh` skill, starts the subagents, fixes what the checks report | The model selected in your Claude Code session |
| Translation (Claude Code mode) | Parallel translator subagents, 4 chunks each | **Sonnet** (`model: "sonnet"` in the skill) |
| Translation (API mode) | `en2zh translate` | **`claude-opus-5-5`** at `--effort medium` by default; change it with `--model` / `--effort` |
| Repair rounds (API mode) | Strings that fail the checks are sent again with the error messages | Same model as the translation |
| Review | `translation-reviewer` agent, several in parallel | **Sonnet** (`model: sonnet` in the agent definition) |

Why:

- **Checks and file rebuilding use no LLM.** Whether a file is safe to write must not depend on a model's judgment. Code checks give the same result every time, cost nothing, and catch the model's mistakes (dropped placeholders, Traditional characters, broken structure).
- **Sonnet for the translator and reviewer subagents.** A run can start many agents in parallel. Sonnet is faster and cheaper and translates documentation and UI text well. Its mistakes are caught by the code checks, by the orchestrating session, and by the review.
- **Opus as the API default.** API runs are unattended, so nobody checks the output during the run. The default favors quality. For large or cost-sensitive runs use `--model claude-sonnet-5-5`; the checks and the review work the same way.
- **A separate reviewer.** The reviewer is a separate agent with its own instructions. It does not see the translators' reasoning, so it reads each pair without bias toward the translation.

To change the models: in API mode use `--model` and `--effort`. In Claude Code mode, edit `model:` in `.claude/agents/translation-reviewer.md` and the `model: "sonnet"` line in `.claude/skills/translate-en-zh/SKILL.md`.

## Install and use in any project

```bash
pip install '/path/to/translateENtoCN[api]'      # or: pipx install /path/to/translateENtoCN, or pip install git+<repo URL>
cd my-other-project
en2zh init                                        # adds .claude/skills/translate-en-zh and .claude/agents/translation-reviewer.md
en2zh init --profile-file en2zh.yaml              # also writes a starter profile to edit
```

After `en2zh init`, Claude Code in that project has the `/translate-en-zh` skill and the reviewer agent. The skill finds the `en2zh` command, uses `en2zh.yaml` if the project has one, and keeps the translation memory next to the output. Existing files are kept unless you pass `--force`.

Without installing, use `PYTHONPATH=src python3 -m en2zh ...` inside this repo (`pip install -e '.[api]'` for development).

## Quick start (API mode)

```bash
export ANTHROPIC_API_KEY=...
en2zh translate examples/en examples/zh                      # default profile: markdown (.md and .json)
en2zh translate locales/en.json locales-zh/                  # one JSON file -> locales-zh/en.zh-Hans.json
en2zh translate cards/ cards-zh/ --profile api-comparison-cards
en2zh translate docs/ docs-zh/ --model claude-sonnet-5-5     # lower cost
en2zh translate docs/ docs-zh/                               # run again later: only new or changed strings are sent
```

`translate` runs every step. It prepares the work folder, reuses memory hits, translates the remaining chunks in parallel (`--workers 4`), re-asks only the strings that fail checks (`--rounds 2`), then assembles, verifies and updates the memory. Pass `--work DIR` to keep the work folder and resume an interrupted run. The default model is `claude-opus-5-5` at `--effort medium`. Server-side refusal fallback is on; `--no-fallback` turns it off.

## Step by step (any translator)

```bash
en2zh prepare SRC work/ --out OUT --profile markdown   # memory hits reused; work/src/chunk*.json + work/BRIEF.md for the rest
# translate: write work/out/chunkNNN.json = {"<id>": "<Chinese>", ...} for every chunk (none if everything was in the memory)
en2zh check work/ --warnings                 # must print OK
en2zh assemble work/ OUT/                    # verified before writing; adds the strings to the memory
en2zh verify SRC OUT/ --profile markdown     # N OK, 0 FAIL
```

## Translation memory

The memory is one JSON file, `OUT/.en2zh-tm.json` by default. Commit it together with the translations.

```json
{
 "version": 1,
 "target": "zh-Hans",
 "entries": {"Call ⟦0⟧ before use.": "使用前先调用 ⟦0⟧。"},
 "files": {"guide.zh-Hans.md": {"source": "<sha256>", "output": "<sha256>"}}
}
```

- **Keys are protected strings.** Code, links and format placeholders are already `⟦n⟧`, so ``Call `init()` before use.`` and ``Call `setup()` before use.`` share one entry.
- **Reuse is checked.** A memory hit is used only if it still passes every check of the current profile; otherwise the string is translated again.
- **Repeats are sent once.** Identical strings within one run are translated once and filled in everywhere.
- **Only verified output is learned.** `assemble` adds the strings of files that passed verification and records the hashes of each source and output file.
- **Hand edits win.** If a translated file was edited after en2zh wrote it and its source did not change, the next `prepare` reads the edited strings back into the memory, so the fix is kept and reused in other files.
- **Changed sources.** A changed sentence is a new key and is translated again. Unchanged sentences in the same file still come from the memory.

| Command | What it does |
|---|---|
| `--tm PATH` | Use this memory file instead of `OUT/.en2zh-tm.json`, for example one file shared by several projects (on `prepare` and `translate`) |
| `--no-tm` | Neither read nor write a memory (fresh translation) |
| `en2zh tm-import SRC OUT` | Fill the memory from translations made earlier or elsewhere. Use it only when OUT matches the current SRC. Files that cannot be paired with their source are reported and skipped. |
| `en2zh tm-prune SRC OUT [--dry-run]` | Drop entries that no current source string uses |
| `en2zh tm-stats OUT` | Show the number of entries and recorded files |

## What is translated and what is protected

| Part | Behavior |
|---|---|
| Headings, paragraphs, list items, block quotes, table cells, footnotes | Translated |
| Front matter values whose key is listed in the profile (`title`, `description`, ...) | Translated; every other value is unchanged |
| Fenced and indented code blocks, HTML blocks and comments, reference definitions | Copied unchanged |
| Inline code, link and image targets, URLs, inline HTML, entities, `{#anchors}` | Replaced by placeholders `⟦0⟧` before translation and restored afterwards |
| Lines matching the profile's `literal_lines` / `skip_lines` | Rewritten by regex or copied, never sent |

### JSON files

| Part | Behavior |
|---|---|
| String values | Translated (all of them, or only those under `json.translate_keys`) |
| Keys, numbers, booleans, `null`, key order, indentation, escapes of untranslated strings | Unchanged, byte for byte: only the translated strings are rewritten in place |
| Values under `json.skip_keys` (`id`, `url`, `href`, `src`, `icon`, `path`, `version`, `$schema`, ...) | Unchanged |
| Values that look like code: URLs, paths, `snake_case`, `camelCase`, `a.b.c`, lower-case enum words (`dark`, `auto`), locale codes (`en-US`), colors, anything with digits | Unchanged (`json.skip_identifiers: false` turns this off) |
| Format placeholders `{name}` `{{count}}` `${x}` `{0}` `%s` `%1$d` `%(name)s` `$t(key)` `@:key`, HTML tags, inline code, URLs | Replaced by `⟦0⟧` before translation and restored afterwards |
| ICU messages `{n, plural, one {# item} other {# items}}` | Syntax protected; only the branch text is translated |

When the source is a folder, `*.md`, `*.markdown` and `*.json` files are picked up. `package.json`, `package-lock.json`, `tsconfig*.json`, `jsconfig*.json`, `composer.json`, `*.schema.json` and dotfiles (including the memory file) are left out by default; change this with the profile's `files.include` / `files.exclude`. A file that is not valid JSON (JSONC/JSON5 with comments, duplicate keys) is reported and skipped. Output keeps the folder structure and adds the tag before the extension: `app.json` -> `app.zh-Hans.json`.

## Checks

Every string is checked in `check` (errors block assembly; warnings are advisory). Memory hits get the same checks:

- every id is translated, no extra ids, placeholders are present exactly once, backtick count unchanged; for JSON values the number of `{` `}` is unchanged
- contains Chinese (or is an identifier-only string copied unchanged); not suspiciously short; no added line breaks
- no Traditional-only characters (the list contains only characters that never occur in Simplified Chinese)
- profile rules: required forms (e.g. `Differences:` -> `差异：`), no ASCII `"`, backslash count
- glossary: warns on Taiwan/Hong Kong terms (`物件`, `支援`, `资讯`, ...)

Every file is verified in `assemble` and `verify`:

- front matter parses strictly (duplicate keys rejected); the key tree is identical; untranslated values are identical; kept prefixes are intact
- code blocks, inline code, link targets and heading levels are unchanged
- JSON: parses strictly (duplicate keys rejected); keys, key order, types and every untranslated value are identical; each translated value keeps its placeholders, tags and code

## Review (translation-reviewer agent)

At the end of a run, an independent reviewer checks every string. It checks that the meaning is right, that nothing is missing or added, that no English is left untranslated, that identifiers are intact and that the terms are mainland Chinese. The output is a report.

```bash
en2zh review-prepare SRC OUT review/ --profile markdown   # pairs every English string with its translation
# the translation-reviewer agent writes review/findings/chunkNNN.json for every review/pairs/chunkNNN.json
en2zh review-check review/                                # every pair reviewed, findings well-formed
en2zh review-report review/ --report OUT-review.md        # REVIEW.md: PASS or ISSUES FOUND, errors and warnings with fixes
```

- `review-prepare` reads SRC and OUT directly, so it also works for translations made earlier or elsewhere. It adds automatic flags (missing, same as source, English left, too short or too long, number missing) and lists missing files and files whose structure no longer matches the source (edited by hand). `--sample 0.2` reviews 20 % of the pairs plus every flagged pair, for a cheaper check.
- The agent is defined in [`.claude/agents/translation-reviewer.md`](.claude/agents/translation-reviewer.md) (`en2zh init` copies it into other projects). The `/translate-en-zh` skill runs it automatically as the last step, with several reviewers in parallel. To review existing translations only, ask Claude Code: "review the Chinese translations in OUT against SRC".
- The reviewer only reports. It never edits translations. Apply its suggestions in OUT yourself or ask Claude to apply them; the memory picks the edits up on the next run.
- [`src/en2zh/review.py`](src/en2zh/review.py) needs only the Python standard library, so the check and report steps can be copied into other projects (`python3 review.py check RW`, `python3 review.py report RW`).

## Profiles

```bash
en2zh profiles
```

- `markdown`: any Markdown or JSON. Translates the Markdown body and the `title`, `description`, `summary`, `subtitle` and `excerpt` front matter fields, and every text value of JSON files.
- `api-comparison-cards`: HarmonyOS ↔ Windows/Android/macOS/iOS API comparison cards. Translates `title`, `aspect`, `detail` and `summary`, and keeps the leading `ApiName: ` of each `detail`. It also turns `Differences:` into `差异：` and translates the sign-off lines.

Write your own as a YAML file (or start from `en2zh init --profile-file en2zh.yaml`) and pass `--profile my.yaml`:

```yaml
name: my-docs
suffix: .zh-Hans.md
front_matter:
  translate: [title, description]
  keep_prefix: {label: '^[A-Z_]+: '}        # keep a leading code before translating
body:
  translate: true
  literal_lines:
    - {match: '^## Changelog$', replace: '## 更新日志'}
  skip_lines: ['^<!-- keep -->']
required: {"Note:": "注意："}
forbid_ascii_quote: false
strict_backslashes: false
rules: |
  - Product names stay in English.
json:
  translate_keys: [label, message, description]   # empty = every string value
  skip_keys: [id, url, icon]
  skip_identifiers: true
files:
  include: ['*.md', '*.json']
  exclude: [package.json]
glossary:
  - {en: workspace, zh: 工作区, avoid: [工作空间]}
```

The general rules are in [`src/en2zh/rules.md`](src/en2zh/rules.md) and the shared glossary is in [`src/en2zh/glossary.yaml`](src/en2zh/glossary.yaml).

## Tests

```bash
python3 tests/test_pipeline.py      # or: pytest
```

The tests use a fake translator (no network). They cover Markdown, JSON, profiles, the review pack, the API loop, and the translation memory: reuse, repeats, hand edits, changed sources, rejected hits, import, prune and `init`.

## Known limitations

- Target language is Simplified Chinese (zh-Hans) only, by design.
- Markdown (`.md`, `.markdown`) with optional YAML front matter, and strict JSON (`.json`). JSONC/JSON5, YAML-only files, `.po` and `.strings` are not supported yet.
- The translation memory matches exact strings only (after placeholders are swapped out). There is no fuzzy matching; a sentence with one changed word is translated again.
- JSON selection is by key name and a code-like heuristic. A real text value that looks like code (a single lower-case word such as `cancel`) stays in English. If you need it translated, list its key in `json.translate_keys` and set `skip_identifiers: false`.
- A multi-line paragraph or list item becomes one line in the output. Table cell padding is normalized.
