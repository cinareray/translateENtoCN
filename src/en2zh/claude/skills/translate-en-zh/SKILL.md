---
name: translate-en-zh
description: Translate English Markdown files (with optional YAML front matter) and JSON files (e.g. i18n locale files) into Simplified Chinese (zh-Hans, mainland terms) with the en2zh tool, keeping code, links, identifiers, format placeholders and untranslated YAML/JSON values byte-identical. A translation memory reuses earlier translations, so only new or changed strings are translated. Strings are extracted, translated by parallel subagents, checked, re-assembled, verified and reviewed. Use when the user asks to translate .md or .json files/folders to Chinese, Simplified Chinese, zh-CN or zh-Hans (also "Çinceye çevir", "翻译成中文"). Arguments: source file or folder, optional output folder and profile.
---

# English -> Simplified Chinese with en2zh

Works in any project. Set these first and expand every path to an absolute path before writing a command or an agent prompt:

- `E`: the en2zh command. `en2zh` if `command -v en2zh` finds it. Otherwise, if the current repo is the en2zh repo itself (it has `src/en2zh/cli.py`), `PYTHONPATH=<repo>/src python3 -m en2zh`. Otherwise stop and tell the user to install it once: `pip install <path or git URL of the en2zh repo>` (or `pipx install ...`). Needs Python 3.9+ and PyYAML.
- `R`: the project root (`git rev-parse --show-toplevel`, or the current folder). Run commands from there.
- `SRC`: the file or folder the user named (folders are searched recursively for `.md`, `.markdown` and `.json`; `package.json`, `tsconfig*.json` and similar config files are left out).
- `OUT`: the output folder the user named; default: a sibling folder of SRC named `<name>-zh-Hans`. Output keeps the folder structure: `OUT/<path>/<file>.zh-Hans.md` or `<file>.zh-Hans.json`. Sources are never modified.
- `PROFILE`: a YAML profile in the project if there is one (`en2zh.yaml`, or what the user names); else `markdown` (default, any Markdown or JSON) or `api-comparison-cards` (HarmonyOS API comparison cards: front matter with `rows`/`cells`/`api_ref`). `E profiles` lists the built-in ones.
- `TM`: the translation memory. Default `OUT/.en2zh-tm.json` (nothing to pass). Pass `--tm PATH` only when the user names a shared memory file; `--no-tm` only when the user asks for a fresh translation without reuse.
- `W`: a NEW folder in the session scratchpad, e.g. `<scratchpad>/en2zh-work`. Never reuse one.

## Two ways to translate
- **Subagents (default in Claude Code, no API key):** steps below.
- **Claude API (unattended, CI):** `E translate SRC OUT --profile PROFILE` does everything end to end, memory included. It needs `ANTHROPIC_API_KEY` (or an `ant auth login` profile) and `pip install anthropic`. Use it only when the user asks for the API mode. It costs money, so confirm before running it on a large folder.

## Translation memory
- `prepare` reuses every string the memory already has (if it still passes the checks) and sends repeated strings only once; only the rest goes into `W/src/chunk*.json`. A run with nothing new has 0 chunks: skip step 2 and go on with assemble.
- `assemble` adds every string of every file it writes to the memory.
- Hand edits in OUT are kept: if a translated file was edited after en2zh wrote it and its source did not change, `prepare` reads the edited strings back into the memory first (it prints `hand edit kept ...`).
- OUT already has translations made without en2zh's memory (no `OUT/.en2zh-tm.json`)? Ask the user whether they match the current sources; if yes, run `E tm-import SRC OUT --profile PROFILE` before step 1 so they are reused.
- `E tm-stats OUT` shows the size; `E tm-prune SRC OUT` drops entries no source uses (only when the user asks).

## Steps (subagent mode)

1. **Prepare**: `E prepare SRC W --profile PROFILE --out OUT` (always pass `--out`: it locates the memory; add `--only-missing` only when the user asks to translate only files that have no translation yet). It prints file and string counts, memory hits, and the strings and chunks left to translate, and writes `W/BRIEF.md`, the translator rules (general rules + profile rules + glossary). Read BRIEF.md once yourself.
2. **Translate in parallel** (skip if 0 chunks): in ONE message, launch `general-purpose` subagents with `model: "sonnet"`, 4 chunks each (`W/src/chunkNNN.json`; 60 chunks -> 15 agents, 1-4 chunks -> 1 agent). Prompt for each:
   `Read W/BRIEF.md first and follow it exactly. Your chunks: NNN NNN NNN NNN. For each, read W/src/chunkNNN.json and write W/out/chunkNNN.json, then run: cd R && E check W NNN — fix every ERROR until it prints OK. Touch no other files. Final answer: "done: NNN ..." plus anything you could not fix.`
   Add any extra rule the user gave in this conversation. Tell the user in one line how many strings came from the memory and how many files/chunks/agents are running.
3. **Check all**: `E check W --warnings` must print `OK ...`. For failures, SendMessage the agent that owns the chunk, or start a new one for it. Read every agent's report: if one reworded text to dodge a checker false positive, invented content, or changed text with a script, fix it in `W/out/*.json` (and fix the checker if it really is wrong). Look at the warnings (glossary terms) and fix the real ones.
4. **Spot-check**: read about 5 random strings from different chunks next to the English. Look for dropped sentences, Taiwan terms, and translated identifiers. For JSON, check that short UI labels use normal mainland UI wording (确定, 取消, 设置).
5. **Assemble**: `E assemble W OUT`. Each file is verified before it is written: strict YAML (duplicate keys rejected); untranslated front matter values, kept prefixes, code blocks, inline code, link targets and heading levels must be unchanged; for JSON, keys, key order, types and untranslated values must be identical and every placeholder kept. Failed files are listed and not written (and not added to the memory). Fix the cause (usually a translation in `W/out`) and assemble again.
6. **Verify**: `E verify SRC OUT --profile PROFILE` must end with `N OK, 0 FAIL`.
7. **Review (always, at the very end)**: an independent check that every string is translated correctly and nothing is left untranslated.
   - `E review-prepare SRC OUT RV --profile PROFILE`, where `RV` is a NEW scratchpad folder, e.g. `<scratchpad>/en2zh-review`. It pairs every English string with its Chinese translation straight from SRC and OUT, adds automatic flags (missing, same as source, English left, too short/long, number missing) and lists missing and unpairable files. For a very large run the user may ask for `--sample 0.2` (20 % plus every flagged pair); otherwise review everything.
   - In ONE message launch `translation-reviewer` agents (`subagent_type: "translation-reviewer"`; if that type is not available in this session, use `general-purpose` with `model: "sonnet"` and start the prompt with `Read R/.claude/agents/translation-reviewer.md and act exactly as the agent it defines.`; if that file does not exist either, run `E init R` first), 4 chunks each (`RV/pairs/chunkNNN.json`). Prompt: `RW = RV. Your chunks: NNN NNN NNN NNN. Check command: cd R && E review-check RV NNN`.
   - `E review-check RV` must print `OK`; resend failing chunks to their agent.
   - `E review-report RV --report <OUT>-review.md` (a sibling of OUT, so the report is kept but is not mixed into the translations). Read the report.
   - Do not change translations because of the review unless the user asks. If they ask, edit the strings in OUT directly (the memory picks the edits up on the next run), run verify again, and run the review again for the changed files only.
8. **Report** in the user's language: output folder, file count, strings reused from the memory vs. newly translated, verify result, what you or the agents fixed, the review result (PASS / ISSUES FOUND, number of errors and warnings, the most important errors with file and suggested fix, missing or unpairable files), the review report path, and oddities found in the source text (e.g. stray backticks, text in another language), and JSON files skipped as invalid.

## Review only

When the user asks to check translations that already exist (no new translation), run step 7 alone and report as in step 8.
