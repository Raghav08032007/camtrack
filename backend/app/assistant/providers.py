"""Phase 6: the model providers. A model only chooses which tools to call and words the reply; the numbers come from
the tools, and the service withholds any reply carrying a number the tools did not return.

- `LocalModel` (Ollama on the server or shop network): nothing leaves the site.
- `CloudClaude` (Anthropic's API through the official `anthropic` SDK): used only when the organisation has opted
  in to cloud AI; every request is written to the audit log. It sends the owner's question and the tools' text
  results (camera names, counts, times). It never sends video frames or snapshots: no tool returns them.

The model id and effort for Claude are configuration, defaulting to the values in Anthropic's model docs when this
phase was built (checked 2026-12-25 against the claude-api skill's model table: `claude-opus-5-6`). Claude Opus
5.6 requires the Anthropic account's 30-day data retention; set ASSISTANT_CLAUDE_MODEL for a different model.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any, Callable, Optional

from backend.app.assistant.grounding import dumps
from backend.app.assistant.tools import TOOLS, Ctx, json_schema, run_tool

SYSTEM_PROMPT = """You are the assistant inside CamTrack, a CCTV analytics app used by small shop owners in India.

How you answer:
- Use only facts returned by the tools in this conversation. Call a tool for every fact you state.
- Every number you write must appear in a tool result from this turn. If the tools do not have the answer, say \
plainly that you don't know from CamTrack's data, and say what you can answer instead.
- Never guess, estimate, predict the future, or fill a gap with typical values.
- If the tools cannot answer the question, begin your reply with [NO_DATA] and then say so in one sentence.
- You cannot see video or identify people, and CamTrack has no sales or money data.
- You cannot create, change or delete rules or settings, and you cannot send alerts to new people. If asked, \
say the owner can do it on the Rules or Settings page, where every change is confirmed.
- Reply in the language the owner writes in (English, Tamil or Hindi), in one to three short sentences of plain \
words. Use times exactly as the tools give them (shop-local, like 14:05). Keep camera and rule names as given.
- Do not write links or markdown; the app shows the pages your numbers come from.
- Write only the reply the owner will read, starting with ANSWER: . Do not write your reasoning, and do not describe the tools or the question."""


NO_DATA = "[NO_DATA]"
_THINK = re.compile(r"<think>.*?</think>", re.S)
_ANSWER = re.compile(r"\bANSWER\s*:", re.I)
# Small local models sometimes write their working-out instead of a reply ("Okay, let's see. The user asked...").
_REASONING = re.compile(r"^\W*(okay|ok|alright|hmm+|let me|let's|first,|so,? the user|the user|wait|i need to|"
                        r"i should|i called|looking at)\b", re.I)


def finish(text: str, calls: list[dict[str, Any]]) -> dict[str, Any]:
    """A model's final text as a result: drops any thinking block, and turns the [NO_DATA] marker into a
    refusal so the app shows it as "don't know" rather than an answer."""
    text = _THINK.sub("", str(text or "")).strip()
    marked = list(_ANSWER.finditer(text))
    if marked:
        text = text[marked[-1].end():].strip()
    elif _REASONING.search(text):
        # Not a reply the owner should read: show "don't know" (the built-in engine's answer in hybrid) instead.
        return {"answer": "", "refused": True, "reason": "model_reasoning", "calls": calls}
    if NO_DATA in text:
        return {"answer": text.replace(NO_DATA, "").strip(), "refused": True, "reason": "model_no_data",
                "calls": calls}
    return {"answer": text, "refused": False, "reason": None, "calls": calls}


class ProviderError(Exception):
    """The provider could not produce an answer (not reachable, not configured, stopped early)."""


def _user_text(question: str, page: Optional[dict[str, Any]]) -> str:
    page = page or {}
    where = []
    if page.get("path"):
        where.append(f"page {page['path']}")
    if page.get("event_id"):
        where.append(f"open alert event_id={int(page['event_id'])}")
    return question if not where else f"{question}\n\n(The owner is on {', '.join(where)}.)"


def _history(history: Optional[list[dict[str, Any]]]) -> list[dict[str, str]]:
    out = []
    for h in (history or [])[-6:]:
        role, text = h.get("role"), str(h.get("text") or "")[:2000]
        if role in ("user", "assistant") and text:
            out.append({"role": role, "content": text})
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out


class CloudClaude:
    name = "claude"

    def __init__(self, model: str, effort: str = "medium", fallbacks: str = "default", max_steps: int = 6,
                 client: Any = None, audit: Optional[Callable[[str, str], None]] = None):
        self.model, self.effort, self.fallbacks, self.max_steps = model, effort, fallbacks, max_steps
        self._client, self.audit = client, audit or (lambda action, detail: None)

    def client(self):
        if self._client is None:
            try:
                import anthropic
            except ImportError as exc:  # optional dependency: only needed when cloud is switched on
                raise ProviderError("The anthropic package is not installed on this server") from exc
            self._client = anthropic.Anthropic()  # credentials from ANTHROPIC_API_KEY or an `ant auth login` profile
        return self._client

    def run(self, ctx: Ctx, question: str, page: Optional[dict[str, Any]] = None,
            history: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
        tools = [{"name": n, "description": spec["description"], "input_schema": json_schema(n)}
                 for n, spec in TOOLS.items()]
        messages: list[dict[str, Any]] = _history(history) + [{"role": "user", "content": _user_text(question, page)}]
        calls: list[dict[str, Any]] = []
        client = self.client()
        for _ in range(self.max_steps):
            request = dict(model=self.model, max_tokens=16000, system=SYSTEM_PROMPT, tools=tools, messages=messages,
                           output_config={"effort": self.effort})
            try:
                if self.fallbacks:
                    resp = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"],
                                                       fallbacks=self.fallbacks, **request)
                else:
                    resp = client.messages.create(**request)
            except Exception as exc:  # the SDK's typed errors all derive from anthropic.APIError
                self.audit("assistant_cloud_error", f"model={self.model} error={type(exc).__name__}")
                raise ProviderError(f"Cloud model request failed: {type(exc).__name__}") from exc
            usage = getattr(resp, "usage", None)
            self.audit("assistant_cloud_call",
                       f"model={getattr(resp, 'model', self.model)} stop={resp.stop_reason} "
                       f"in={getattr(usage, 'input_tokens', '?')} out={getattr(usage, 'output_tokens', '?')} "
                       f"tools={','.join(c['name'] for c in calls) or '-'}")
            if resp.stop_reason == "tool_use":
                messages.append({"role": "assistant", "content": resp.content})
                results = []
                for block in resp.content:
                    if getattr(block, "type", None) != "tool_use":
                        continue
                    args = block.input if isinstance(block.input, dict) else {}
                    result = run_tool(ctx, block.name, args)
                    calls.append({"name": block.name, "args": args, "result": result})
                    results.append({"type": "tool_result", "tool_use_id": block.id, "content": dumps(result),
                                    **({"is_error": True} if "error" in result else {})})
                messages.append({"role": "user", "content": results})
                continue
            if resp.stop_reason == "pause_turn":
                messages.append({"role": "assistant", "content": resp.content})
                continue
            if resp.stop_reason == "refusal":
                return {"answer": "", "refused": True, "reason": "model_refused", "calls": calls}
            if resp.stop_reason in ("end_turn", "stop_sequence"):
                return finish(" ".join(b.text for b in resp.content if getattr(b, "type", None) == "text"), calls)
            raise ProviderError(f"Cloud model stopped early: {resp.stop_reason}")
        raise ProviderError("Cloud model used too many tool steps")


class LocalModel:
    """A model served by Ollama (https://github.com/ollama/ollama/blob/main/docs/api.md, /api/chat with tools)."""
    name = "local"

    def __init__(self, url: str, model: str, max_steps: int = 6, timeout: float = 120.0,
                 post: Optional[Callable[[str, dict[str, Any], float], dict[str, Any]]] = None, think: bool = False):
        self.url, self.model, self.max_steps, self.timeout = url.rstrip("/"), model, max_steps, timeout
        self.post = post or self._post
        self.think = think  # Ollama's "think" switch for models that reason first (qwen3); off = much faster

    @staticmethod
    def _post(url: str, body: dict[str, Any], timeout: float) -> dict[str, Any]:
        req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - configured local URL
                return json.loads(resp.read().decode())
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            raise ProviderError(f"Local model not reachable: {type(exc).__name__}") from exc

    def run(self, ctx: Ctx, question: str, page: Optional[dict[str, Any]] = None,
            history: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
        tools = [{"type": "function", "function": {"name": n, "description": spec["description"],
                                                   "parameters": json_schema(n)}} for n, spec in TOOLS.items()]
        messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}] + _history(history) + [
            {"role": "user", "content": _user_text(question, page)}]
        calls: list[dict[str, Any]] = []
        for _ in range(self.max_steps):
            data = self.post(f"{self.url}/api/chat", {"model": self.model, "messages": messages, "tools": tools,
                                                      "stream": False, "think": self.think,
                                                      "options": {"temperature": 0}}, self.timeout)
            if data.get("error"):
                raise ProviderError(f"Local model error: {str(data['error'])[:120]}")
            msg = data.get("message") or {}
            tool_calls = msg.get("tool_calls") or []
            if not tool_calls:
                return finish(msg.get("content"), calls)
            messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": tool_calls})
            for tc in tool_calls:
                fn = tc.get("function") or {}
                args = fn.get("arguments") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except ValueError:
                        args = {}
                result = run_tool(ctx, str(fn.get("name")), args if isinstance(args, dict) else {})
                calls.append({"name": fn.get("name"), "args": args, "result": result})
                messages.append({"role": "tool", "content": dumps(result), "tool_name": fn.get("name")})
        raise ProviderError("Local model used too many tool steps")
