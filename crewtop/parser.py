"""Parse one line of `claude --output-format stream-json` into simple Events."""
from __future__ import annotations

import json
from dataclasses import dataclass, field


@dataclass
class Event:
    kind: str  # init | ctx | text | tool_use | tool_result | result | exit
    data: dict = field(default_factory=dict)


def _flatten(content) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content or [] if isinstance(b, dict))


def parse_line(line: str) -> list[Event]:
    try:
        d = json.loads(line.lstrip("﻿"))
    except ValueError:
        return []
    t = d.get("type")
    if t == "system" and d.get("subtype") == "init":
        return [Event("init", {"session_id": d.get("session_id"), "model": d.get("model"), "cwd": d.get("cwd")})]
    if t == "stream_event":
        ev = d.get("event", {})
        if ev.get("type") == "message_start":
            u = ev.get("message", {}).get("usage", {})
            ctx = sum(u.get(k, 0) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            return [Event("ctx", {"tokens": ctx})]
        delta = ev.get("delta", {})
        if ev.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
            return [Event("text", {"text": delta["text"]})]
        return []
    if t == "assistant":  # text was already streamed; only tool calls are taken from here
        return [Event("tool_use", {"id": b["id"], "name": b["name"], "input": b.get("input", {})})
                for b in d.get("message", {}).get("content", []) if b.get("type") == "tool_use"]
    if t == "user":
        c = d.get("message", {}).get("content")
        if not isinstance(c, list):
            return []
        return [Event("tool_result", {"id": b["tool_use_id"], "content": _flatten(b.get("content")),
                                      "is_error": bool(b.get("is_error"))})
                for b in c if isinstance(b, dict) and b.get("type") == "tool_result"]
    if t == "rate_limit_event":  # 5h / 7d plan usage, e.g. {"five_hour": (0.29, resetsAt)}
        w = d.get("rate_limit_info", {}).get("unifiedWindows", {})
        return [Event("quota", {"windows": {k: (v.get("utilization", 0), v.get("resetsAt", 0)) for k, v in w.items()}})]
    if t == "result":
        return [Event("result", {
            "is_error": bool(d.get("is_error")), "cost": d.get("total_cost_usd", 0.0),
            "duration_ms": d.get("duration_ms", 0), "usage": d.get("usage", {}),
            "denials": d.get("permission_denials", []), "text": d.get("result", ""),
            "session_id": d.get("session_id")})]
    return []


class AgyParser:
    """Antigravity CLI (`agy -p= --output-format stream-json`) → the same Events as parse_line.

    Stateful: remembers which tool steps were announced and which were denied in the current turn.
    """

    def __init__(self):
        self.seen: set[str] = set()
        self.denials: list[dict] = []

    def feed(self, line: str) -> list[Event]:
        try:
            d = json.loads(line.lstrip("﻿"))
        except ValueError:
            return []  # non-JSON noise such as "jetski: ..." warnings
        kind, body = d.get("event"), d.get(d.get("event"), {})
        if kind == "init":
            return [Event("init", {"session_id": d.get("conversation_id"), "model": None, "cwd": body.get("cwd")})]
        if kind == "step_update":
            return self._step(body)
        if kind == "result":
            u = body.get("usage", {})
            ev = Event("result", {
                "is_error": body.get("status") != "SUCCESS", "cost": 0.0,  # agy reports no cost
                "duration_ms": int(body.get("duration_seconds", 0) * 1000), "cumulative": True,
                "usage": {"input_tokens": u.get("input_tokens", 0), "output_tokens": u.get("output_tokens", 0),
                          "cache_read_input_tokens": u.get("cache_read_tokens", 0)},
                "denials": self.denials, "text": body.get("error") or body.get("response", ""),
                "session_id": body.get("conversation_id")})
            self.denials, self.seen = [], set()
            return [ev]
        return []

    def _step(self, s: dict) -> list[Event]:
        t, state = s.get("step_type"), s.get("state")
        if t == "agent_response":
            # the DONE step carries the last piece of text too
            out = [Event("text", {"text": s["text_delta"]})] if s.get("text_delta") else []
            u = s.get("usage")
            if state == "DONE" and u:
                out.append(Event("ctx", {"tokens": u.get("input_tokens", 0) + u.get("cache_read_tokens", 0)}))
            return out
        if t != "tool":
            return []
        info, tid = s.get("tool_info", {}), f"{s.get('conversation_id')}:{s.get('step_index')}"
        out = []
        if tid not in self.seen:
            self.seen.add(tid)
            out.append(Event("tool_use", {"id": tid, "name": s.get("tool_name", "?"), "input": info.get("parameters", {})}))
        if state == "DONE":
            out.append(Event("tool_result", {"id": tid, "content": info.get("output") or "ok", "is_error": False}))
        elif state == "ERROR":
            msg = (info.get("error") or {}).get("message", "tool error")
            if "permission" in msg.lower():
                self.denials.append({"tool_name": s.get("tool_name", "?")})
            out.append(Event("tool_result", {"id": tid, "content": msg, "is_error": True}))
        return out
