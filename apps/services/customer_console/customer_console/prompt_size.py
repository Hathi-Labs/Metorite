"""How many tokens a chat request holds, as an ESTIMATE (task 7139).

The Console has no tokenizer, and each vendor counts in its own way. This
number sizes the credit hold of a call. It is close enough to say "can this
organization pay for the call", and no more.

🔴 **A picture is not text.** A picture travels as base64 inside the message.
The first estimate counted those characters as words. A photo of 3 MB then
read as one million tokens, and the hold refused a customer who could pay.

⚠️ **The schemas of the tools count.** The vendor bills them as prompt. An
agent sends more tokens of schemas than of words, and the first estimate
left them out.
"""
from __future__ import annotations

import json
from typing import Any

#: The usual rough figure for text.
CHARS_PER_TOKEN = 4

#: One picture. The vendors bill about 260 to 5,000 tokens for one, by its
#: size. We cannot see the size here, so this is the high end.
IMAGE_TOKENS = 5_000

#: A document or a sound, as base64. One PDF page is about 50 KB (67,000
#: characters) and about 2,500 tokens. So 25 characters for one token.
MEDIA_CHARS_PER_TOKEN = 25


def _text(value: Any) -> int:
    chars = len(value) if isinstance(value, str) else len(_json(value))
    return chars // CHARS_PER_TOKEN


def _json(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(value)


def _part(part: Any) -> int:
    """One part of a content list."""
    if not isinstance(part, dict):
        return _text(part)
    kind = str(part.get("type") or "")
    if kind == "text":
        return _text(part.get("text") or "")
    if kind in ("image_url", "image", "input_image"):
        return IMAGE_TOKENS
    if kind in ("file", "document", "input_file", "input_audio", "audio"):
        return max(IMAGE_TOKENS, len(_json(part)) // MEDIA_CHARS_PER_TOKEN)
    return _text(part)


def estimate_prompt_tokens(messages: list[Any], tools: Any = None) -> int:
    """The tokens of one request: its messages and its tool schemas."""
    total = 1
    for message in messages:
        if not isinstance(message, dict):
            continue
        content = message.get("content")
        if isinstance(content, list):
            total += sum(_part(p) for p in content)
        elif content:
            total += _text(content)
        if message.get("tool_calls"):
            total += _text(message["tool_calls"])
    if tools:
        total += _text(tools)
    return total
