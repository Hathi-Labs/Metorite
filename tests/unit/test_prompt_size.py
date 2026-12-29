"""The token estimate of a chat request (task 7139). Pure, no database."""
from customer_console.prompt_size import IMAGE_TOKENS, MAX_MEDIA_TOKENS, estimate_prompt_tokens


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


def test_a_pdf_that_travels_as_a_picture_counts_as_a_document():
    # The vendor goes by the media type, so this is a file of 100,000 tokens.
    uri = "data:application/pdf;base64," + "A" * 2_500_000
    assert estimate_prompt_tokens(_user([{"type": "image_url", "image_url": {"url": uri}}])) > 99_000
    assert estimate_prompt_tokens(_user([{"type": "image_url", "image_url": uri}])) > 99_000
    named = {"type": "image_url", "image_url": {
        "url": "https://x.test/a", "format": "application/pdf"}}
    assert estimate_prompt_tokens(_user([named])) == 1 + IMAGE_TOKENS


def test_a_text_file_counts_its_text_and_a_scan_has_a_top():
    plain = {"type": "file", "file": {"file_data": "data:text/plain;base64," + "A" * 4_000_000}}
    assert 749_000 < estimate_prompt_tokens(_user([plain])) < 751_000
    scan = {"type": "file", "file": {"file_data": "A" * 60_000_000}}
    assert estimate_prompt_tokens(_user([scan])) == 1 + MAX_MEDIA_TOKENS


def test_the_reasoning_of_earlier_turns_and_the_answer_schema_count():
    turn = {"role": "assistant", "content": "ok", "reasoning_content": "r" * 8000}
    assert estimate_prompt_tokens([turn]) > 2000
    assert estimate_prompt_tokens(_user("hi"), None, {"schema": "s" * 4000}) > 1000


def test_text_that_is_not_latin_counts_by_its_bytes():
    assert estimate_prompt_tokens(_user("\u0928" * 400)) == 301


def test_a_very_deep_value_never_raises():
    deep: list = []
    for _ in range(100_000):
        deep = [deep]
    assert estimate_prompt_tokens(_user("hi"), deep) >= 1


def test_the_bill_of_a_picture_takes_the_low_end():
    part = {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}
    assert estimate_prompt_tokens(_user([part] * 4), picture=260) == 1 + 4 * 260
