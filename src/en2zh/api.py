"""Translate prepared chunks with the Claude API (Messages endpoint, structured JSON output)."""
from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed

from .profile import load_profile
from .work import _dump, check_chunk, chunk_ids, load_out, meta

DEFAULT_MODEL = "claude-opus-5-5"

SCHEMA = {
    "type": "object",
    "properties": {
        "translations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"id": {"type": "integer"}, "zh": {"type": "string"}},
                "required": ["id", "zh"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["translations"],
    "additionalProperties": False,
}

TASK = (
    "Translate every item below into Simplified Chinese following the rules in the system prompt. "
    "Return one entry per input id, nothing else. Items are strings from Markdown and JSON files; "
    "placeholders like ⟦0⟧ stand for code, links or format placeholders and must appear exactly once each, unchanged."
)


class Translator:
    def __init__(self, model: str = DEFAULT_MODEL, effort: str = "medium", fallback: bool = True):
        try:
            import anthropic
        except ImportError as e:  # pragma: no cover
            raise SystemExit("the API mode needs the SDK: pip install 'en2zh[api]'") from e
        self.anthropic = anthropic
        self.client = anthropic.Anthropic()  # ANTHROPIC_API_KEY, or an `ant auth login` profile
        self.model = model
        self.effort = effort
        self.fallback = fallback

    def translate(self, brief: str, items: list[dict], feedback: str = "") -> dict[str, str]:
        content = TASK + "\n\n" + json.dumps(items, ensure_ascii=False)
        if feedback:
            content += "\n\nA previous attempt had these problems; fix them:\n" + feedback
        kwargs = dict(
            model=self.model,
            max_tokens=64000,
            system=[{"type": "text", "text": brief, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": content}],
            output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": SCHEMA}},
        )
        if self.fallback:
            stream = self.client.beta.messages.stream(
                betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
        else:
            stream = self.client.messages.stream(**kwargs)
        with stream as s:
            msg = s.get_final_message()
        if msg.stop_reason == "refusal":
            raise RuntimeError(f"model declined the request ({getattr(msg, 'stop_details', None)})")
        if msg.stop_reason == "max_tokens":
            raise RuntimeError("output hit max_tokens; use a smaller --chunk-chars")
        text = next(b.text for b in msg.content if b.type == "text")
        data = json.loads(text)
        return {str(t["id"]): t["zh"] for t in data["translations"]}


def translate_work(work: str, model: str = DEFAULT_MODEL, effort: str = "medium", workers: int = 4,
                   rounds: int = 2, fallback: bool = True, log=print) -> dict:
    """Translate every chunk that has no valid output yet, then repair failing strings."""
    m = meta(work)
    prof, _ = load_profile(m["profile"])
    brief = open(os.path.join(work, "BRIEF.md"), encoding="utf-8").read()
    tr = Translator(model, effort, fallback)

    def src(c):
        return json.load(open(os.path.join(work, "src", f"chunk{c}.json"), encoding="utf-8"))

    def run(c, only_ids=None, feedback=""):
        items = src(c)
        if only_ids is not None:
            items = [s for s in items if str(s["id"]) in only_ids]
        got = tr.translate(brief, items, feedback)
        out = load_out(work, c) or {}
        out.update({k: v for k, v in got.items() if k in {str(s["id"]) for s in items}})
        _dump(os.path.join(work, "out", f"chunk{c}.json"), out)
        return c

    todo = [c for c in chunk_ids(work) if check_chunk(work, c, prof)[0]]
    for attempt in range(rounds + 1):
        if not todo:
            break
        jobs = {}
        with ThreadPoolExecutor(max_workers=workers) as ex:
            for c in todo:
                errs, _ = check_chunk(work, c, prof)
                if attempt == 0 or "*" in errs:
                    jobs[ex.submit(run, c)] = c
                else:
                    fb = "\n".join(f"- id {k}: {'; '.join(v)}" for k, v in errs.items())
                    jobs[ex.submit(run, c, set(errs), fb)] = c
            for f in as_completed(jobs):
                c = jobs[f]
                try:
                    f.result()
                    log(f"chunk {c}: translated" + (f" (repair round {attempt})" if attempt else ""))
                except Exception as e:  # keep going; the chunk is retried next round
                    log(f"chunk {c}: failed: {e}")
        todo = [c for c in chunk_ids(work) if check_chunk(work, c, prof)[0]]
    return {"remaining": todo}
