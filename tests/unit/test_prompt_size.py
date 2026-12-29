"""The token estimate of a chat request (task 7139). Pure, no database."""
from customer_console.prompt_size import IMAGE_TOKENS, estimate_prompt_tokens


def _user(content):
    return [{"role": "user", "content": content}]


def test_text_is_four_characters_for_one_token():
    assert estimate_prompt_tokens(_user("x" * 400)) == 101


def test_a_picture_counts_as_a_picture_whatever_its_bytes():
    part = {"type": "image_url", "image_url": {"url": "data:;base64," + "A" * 3_000_000}}
    assert estimate_prompt_tokens(_user([part, part])) == 1 + 2 * IMAGE_TOKENS


def test_a_long_document_counts_by_its_size_and_a_short_one_has_a_floor():
    big = {"type": "file", "file": {"file_data": "A" * 2_500_000}}
    small = {"type": "file", "file": {"file_data": "A" * 10}}
    assert 100_000 <= estimate_prompt_tokens(_user([big])) < 101_000
    assert estimate_prompt_tokens(_user([small])) == 1 + IMAGE_TOKENS


def test_the_tool_schemas_and_the_tool_calls_count():
    bare = estimate_prompt_tokens(_user("hi"))
    tools = [{"type": "function", "function": {"name": "f", "description": "d" * 4000}}]
    assert estimate_prompt_tokens(_user("hi"), tools) > bare + 1000
    call = {"role": "assistant", "content": None, "tool_calls": [{"arguments": "a" * 4000}]}
    assert estimate_prompt_tokens([call]) > 1000


def test_a_strange_message_never_raises():
    odd = ["text", {}, {"content": 5}, {"content": [None, 7, {"type": None}]}]
    assert estimate_prompt_tokens(odd) >= 1
