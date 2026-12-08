"""Optional LLM features. Works with any OpenAI-compatible endpoint or the Anthropic API.

OpenAI-compatible covers OpenAI, Ollama, LM Studio, vLLM, OpenRouter, Groq and other
gateways that expose /v1/chat/completions. Nothing is sent anywhere unless you set
FOLIO_LLM_PROVIDER.
"""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from .config import Settings


class LLMError(RuntimeError):
    pass


MAX_CONTEXT_CHARS = 60_000

SUMMARY_STYLES: dict[str, str] = {
    "appraisal": (
        "Write a self-appraisal draft for a performance review, in the first person. "
        "Use these Markdown sections: '## Highlights', '## Impact & outcomes', '## Wins', "
        "'## Lessons learned', '## Growth areas', '## Evidence'. Under Evidence, list the "
        "notes you relied on as '- YYYY-MM-DD — title'. Be specific: keep numbers, names of "
        "releases, systems and stakeholders exactly as written. Never invent facts."
    ),
    "weekly": (
        "Write a short weekly recap in the first person with sections '## Done', "
        "'## Went well', '## Could be better', '## Next'. Keep it under 250 words."
    ),
    "lessons": (
        "Extract the recurring lessons and patterns across these notes. Group them into "
        "3-7 themes as '## Theme' headings, each with 2-4 bullets citing the note date."
    ),
}

ACTIONS_PROMPT = (
    "Read the note below and extract concrete, actionable follow-ups the author should do. "
    "Ignore things already done. Each item starts with a verb and is under 20 words. "
    "If a deadline is stated, put it in 'due' as YYYY-MM-DD, otherwise null. "
    'Reply with ONLY a JSON array like [{"text": "...", "due": null}]. Return [] if none.'
)

SYSTEM = (
    "You are the assistant inside Folio, a private professional journal. You help the "
    "author remember and articulate their own work. Use only the notes provided."
)


def _notes_context(notes: list[dict[str, Any]]) -> str:
    parts, used = [], 0
    for n in notes:
        chunk = (
            f"### {n['note_date']} — {n['title']}\n"
            f"category: {n['category']}; tags: {', '.join(n.get('tags', [])) or '-'}\n\n"
            f"{n.get('body', '').strip()}\n"
        )
        if used + len(chunk) > MAX_CONTEXT_CHARS:
            parts.append(f"\n[{len(notes) - len(parts)} more notes omitted for length]")
            break
        parts.append(chunk)
        used += len(chunk)
    return "\n---\n".join(parts)


async def complete(settings: Settings, prompt: str, max_tokens: int = 1800) -> str:
    if not settings.llm_enabled:
        raise LLMError("AI is not configured. Set FOLIO_LLM_PROVIDER and FOLIO_LLM_MODEL.")
    try:
        async with httpx.AsyncClient(timeout=settings.llm_timeout) as client:
            if settings.llm_provider == "anthropic":
                r = await client.post(
                    f"{settings.llm_base_url}/v1/messages",
                    headers={
                        "x-api-key": settings.llm_api_key or "",
                        "anthropic-version": "2023-06-01",
                        "content-type": "application/json",
                    },
                    json={
                        "model": settings.llm_model,
                        "max_tokens": max_tokens,
                        "system": SYSTEM,
                        "messages": [{"role": "user", "content": prompt}],
                    },
                )
                r.raise_for_status()
                data = r.json()
                return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")

            headers = {"content-type": "application/json"}
            if settings.llm_api_key:
                headers["authorization"] = f"Bearer {settings.llm_api_key}"
            r = await client.post(
                f"{settings.llm_base_url}/chat/completions",
                headers=headers,
                json={
                    "model": settings.llm_model,
                    "max_tokens": max_tokens,
                    "temperature": 0.3,
                    "messages": [
                        {"role": "system", "content": SYSTEM},
                        {"role": "user", "content": prompt},
                    ],
                },
            )
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"] or ""
    except httpx.HTTPStatusError as e:
        raise LLMError(f"LLM request failed ({e.response.status_code}): {e.response.text[:300]}") from e
    except httpx.HTTPError as e:
        raise LLMError(f"Could not reach the LLM endpoint: {e}") from e
    except (KeyError, IndexError, ValueError) as e:
        raise LLMError(f"Unexpected LLM response: {e}") from e


async def summarize(settings: Settings, notes: list[dict[str, Any]], style: str, focus: str | None) -> str:
    if not notes:
        raise LLMError("No notes match these filters.")
    instructions = SUMMARY_STYLES.get(style, SUMMARY_STYLES["appraisal"])
    span = f"{notes[-1]['note_date']} to {notes[0]['note_date']}"
    prompt = (
        f"{instructions}\n\n"
        + (f"Extra focus from the author: {focus}\n\n" if focus else "")
        + f"There are {len(notes)} notes covering {span}.\n\n<notes>\n{_notes_context(notes)}\n</notes>"
    )
    return (await complete(settings, prompt)).strip()


def parse_action_items(text: str) -> list[dict[str, Any]]:
    """Parse the model's JSON array, tolerating code fences and stray prose."""
    match = re.search(r"\[.*\]", text, flags=re.S)
    if not match:
        return []
    try:
        items = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []
    out = []
    for it in items if isinstance(items, list) else []:
        if isinstance(it, str):
            it = {"text": it}
        if not isinstance(it, dict) or not str(it.get("text", "")).strip():
            continue
        due = it.get("due")
        if not (isinstance(due, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", due)):
            due = None
        out.append({"text": str(it["text"]).strip()[:300], "due": due})
    return out[:15]


async def extract_actions(settings: Settings, note: dict[str, Any]) -> list[dict[str, Any]]:
    prompt = f"{ACTIONS_PROMPT}\n\n<note date=\"{note['note_date']}\" title=\"{note['title']}\">\n{note['body']}\n</note>"
    return parse_action_items(await complete(settings, prompt, max_tokens=800))
