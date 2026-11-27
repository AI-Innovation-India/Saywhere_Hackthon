"""PLAN B - VoiceKit: a reusable voice-first conversation engine.

Edit kit/config.json for any problem statement (fields to collect, persona, rules).
Speech in/out reuses SayWhere's /api/stt and /api/tts (Sarvam or browser).
The LLM keeps the conversation going and fills a structured form; without an API key
it runs a simple scripted mode so the screen still works.
"""
from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

import httpx
from fastapi import APIRouter
from pydantic import BaseModel

from .dialog import detect_lang

ROOT = Path(__file__).resolve().parent.parent
router = APIRouter()
KIT_SESSIONS: dict[str, dict] = {}


def cfg() -> dict:
    return json.loads((ROOT / "kit" / "config.json").read_text(encoding="utf-8"))


def system_prompt(c: dict) -> str:
    fields = "\n".join(f'- {f["name"]}: {f["label"]}' for f in c["fields"])
    rules = "\n".join(f"- {r}" for r in c["rules"])
    return (f'{c["persona"]}\nGoal: {c["goal"]}\nFields to fill:\n{fields}\nRules:\n{rules}\n'
            'Reply ONLY as JSON: {"reply": what you say next (short, spoken style, same language as the user), '
            '"fields": {field_name: value or null}, "done": true when the user confirmed the summary}')


def call_llm(messages: list[dict]) -> dict | None:
    key, gkey = os.getenv("OPENAI_API_KEY"), os.getenv("GEMINI_API_KEY")
    try:
        if key:
            r = httpx.post(os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1") + "/chat/completions",
                           headers={"Authorization": f"Bearer {key}"}, timeout=12,
                           json={"model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"), "temperature": 0.2,
                                 "response_format": {"type": "json_object"}, "messages": messages})
            return json.loads(r.json()["choices"][0]["message"]["content"])
        if gkey:
            model = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
            sys_txt = messages[0]["content"]
            contents = [{"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}]}
                        for m in messages[1:]]
            r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gkey}",
                           timeout=12, json={"systemInstruction": {"parts": [{"text": sys_txt}]}, "contents": contents,
                                             "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}})
            return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
    except Exception:
        return None
    return None


class KitTurn(BaseModel):
    session: str | None = None
    text: str = ""


@router.get("/api/kit/config")
def kit_config():
    c = cfg()
    return {"title": c["title"], "greeting": c["greeting"], "fields": c["fields"],
            "llm": bool(os.getenv("OPENAI_API_KEY") or os.getenv("GEMINI_API_KEY"))}


@router.post("/api/kit/turn")
def kit_turn(t: KitTurn):
    c = cfg()
    s = KIT_SESSIONS.get(t.session or "")
    if s is None:
        s = {"id": uuid.uuid4().hex[:8], "messages": [{"role": "system", "content": system_prompt(c)}],
             "fields": {f["name"]: None for f in c["fields"]}, "scripted_i": 0}
        KIT_SESSIONS[s["id"]] = s
    lang = detect_lang(t.text)
    s["messages"].append({"role": "user", "content": t.text})
    out = call_llm(s["messages"])
    if out is None:   # scripted fallback: fill fields in order, ask for the next one
        names = [f["name"] for f in c["fields"]]
        i = s["scripted_i"]
        if i < len(names):
            s["fields"][names[i]] = t.text
            s["scripted_i"] += 1
        nxt = next((f for f in c["fields"] if not s["fields"][f["name"]]), None)
        reply = f'{nxt["label"]}?' if nxt else "Thank you, I have everything. (scripted mode: add an API key for the real AI)"
        out = {"reply": reply, "fields": s["fields"], "done": nxt is None}
    for k, v in (out.get("fields") or {}).items():
        if v not in (None, "", "null") and k in s["fields"]:
            s["fields"][k] = v
    s["messages"].append({"role": "assistant", "content": json.dumps(out, ensure_ascii=False)})
    return {"session": s["id"], "say": out.get("reply", ""), "fields": s["fields"],
            "done": bool(out.get("done")), "lang": lang}
