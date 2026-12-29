"""How many tokens a chat request holds, as an ESTIMATE (task 7139).

The Console has no tokenizer, and each vendor counts in its own way. This
number sizes the credit hold of a call. It is close enough to say "can this
organization pay for the call". A stopped answer also bills by it (`cut_answer`),
with the low picture size.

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

#: The same for the BILL of a stopped answer: the low end. An estimate that is
#: wrong must cost us and not the customer.
PICTURE_TOKENS_FOR_BILL = 260

#: A document or a sound, as base64. One PDF page is about 50 KB (67,000
#: characters) and about 2,500 tokens. So 25 characters for one token.
MEDIA_CHARS_PER_TOKEN = 25


#: No model reads more than this, so a scan of many megabytes stops here.
MAX_MEDIA_TOKENS = 1_000_000

#: The keys that can name the media type of a part, beside its data URI.
_TYPE_KEYS = ("format", "mime_type", "media_type", "content_type")


def _bytes(value: Any) -> int:
    """The size as UTF-8. One Hindi letter is three bytes and about one token."""
    if isinstance(value, str):
        return len(value) if value.isascii() else len(value.encode("utf-8", "surrogatepass"))
    try:
        return _bytes(json.dumps(value, ensure_ascii=False, default=str))
    except (TypeError, ValueError):
        return _bytes(str(value))
    except RecursionError:
        return MAX_MEDIA_TOKENS * CHARS_PER_TOKEN


def _text(value: Any) -> int:
    return _bytes(value) // CHARS_PER_TOKEN


def _media_types(part: dict[str, Any]) -> list[str]:
    """Each media type that this part names: in a data URI, or in a key."""
    found = []
    inner = [v for v in part.values() if isinstance(v, dict)]
    for holder in (part, *inner):
        found += [str(holder[k]).lower() for k in _TYPE_KEYS if holder.get(k)]
        found += [
            v[5:].split(",", 1)[0].split(";", 1)[0].lower()
            for v in holder.values()
            if isinstance(v, str) and v[:5].lower() == "data:"
        ]
    return [t for t in found if t]


def _part(part: Any, picture_tokens: int) -> int:
    """One part of a content list."""
    if not isinstance(part, dict):
        return _text(part)
    kind = str(part.get("type") or "")
    if kind == "text":
        return _text(part.get("text") or "")
    picture = kind in ("image_url", "image", "input_image")
    if not picture and kind not in ("file", "document", "input_file", "input_audio", "audio"):
        return _text(part)
    types = _media_types(part)
    # The vendor goes by the media type and not by the name of the part, so a
    # PDF inside `image_url` is a PDF.
    if picture and all(t.startswith("image/") or "/" not in t for t in types):
        return picture_tokens
    if any(t.startswith("text/") for t in types):
        return max(1, _bytes(part) * 3 // 4 // CHARS_PER_TOKEN)
    return min(MAX_MEDIA_TOKENS, max(picture_tokens, _bytes(part) // MEDIA_CHARS_PER_TOKEN))


def estimate_prompt_tokens(
    messages: list[Any], tools: Any = None, response_format: Any = None,
    *, picture: int = IMAGE_TOKENS,
) -> int:
    """The tokens of one request: its messages, its tools and its schema."""
    total = 1
    for message in messages:
        if not isinstance(message, dict):
            continue
        for key, value in message.items():
            if not value or key == "role":
                continue
            if key == "content" and isinstance(value, list):
                total += sum(_part(p, picture) for p in value)
            else:
                # The reasoning and the tool calls of earlier turns too.
                total += _text(value)
    for extra in (tools, response_format):
        if extra:
            total += _text(extra)
    return total
