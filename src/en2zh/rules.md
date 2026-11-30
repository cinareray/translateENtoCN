# Translation rules: English -> Simplified Chinese (zh-Hans, mainland usage)

You translate strings taken from Markdown files (headings, paragraphs, list items, table cells, quotes), from selected YAML front matter fields and from JSON string values (for example UI text in i18n locale files). Each input item is `{"id", "kind", "en"}`; `kind` says where the string came from (`heading`, `paragraph`, `list-item`, `table-cell`, `quote`, `fm:<key>` for a front matter field, or `json:<path>` for a JSON value, e.g. `json:buttons.cancel`). The JSON path is context only: a value under `buttons.*` is a button label, so translate it as one (`Cancel` -> `取消`).

## Output

One translation per input id, covering every id and nothing else.
- Agent mode: write `<work>/out/chunkNNN.json` as ONE JSON object `{"<id>": "<Chinese>", ...}` with the Write tool (valid UTF-8 JSON, backslashes escaped for JSON).
- API mode: the response schema is enforced for you.

## Rules

1. **Faithful and complete.** Translate every sentence. Do not summarize, drop, merge, reorder or add content. If the source repeats a sentence, repeat it. Do not use scripts or machine translation services to produce the Chinese.
2. **Placeholders.** Tokens like `⟦0⟧`, `⟦1⟧` stand for code, links, URLs or HTML. Keep each one exactly once, unchanged, at the natural position in the Chinese sentence. Link text in `[...]` before a placeholder is translated; the brackets stay.
3. **Keep in Latin script, unchanged:** identifiers (API, type, class, function, method, constant, enum, macro, parameter, file and package names), code, command lines, numbers with their units, version strings (e.g. `API level 24`, `Windows 10 build 19041`), product and brand names (HarmonyOS, Windows, Android, macOS, iOS, Linux, GitHub, ...). A sentence-initial "MacOS"/"IOS" is written `macOS`/`iOS`.
4. **Identifier-only strings** (e.g. a table cell or label that is just `FAST DSP Ctoz` or `LOG DEBUG`) are copied unchanged. Never invent a description for them.
5. **Punctuation.** Use Chinese punctuation inside Chinese sentences: ，。；：（ ）、？！“ ”. Put a space between Chinese and Latin words only where it reads naturally (`使用 HarmonyOS API`); be consistent.
6. **Characters and terms.** Simplified characters only. Use mainland (PRC) terminology, not Taiwan or Hong Kong terms; follow the glossary below.
7. **One line.** No line breaks inside a translation unless the source string itself contains one.
8. **UI strings (JSON).** Short labels get the usual mainland UI wording (`OK` -> `确定`, `Settings` -> `设置`, `Sign in` -> `登录`). Format placeholders such as `{name}`, `{{count}}`, `%s`, `%1$d` are already replaced by `⟦N⟧`. If an ICU message is still visible (`{count, plural, one {...} other {...}}`), keep all its syntax and every branch unchanged and translate only the text inside the branches; never add or remove `{` `}`.
9. **Markdown inside strings.** Keep emphasis markers (`**`, `*`, `_`) around the corresponding Chinese words; keep escaped characters such as `\*`.

## Checker

Agent mode: after writing a chunk, run the check command you were given and fix every ERROR until it prints OK. If you believe an ERROR is a false positive of the checker (for example it flags a character that is valid Simplified Chinese), do NOT reword the translation to get around it. Keep the correct text and report the exact message.
