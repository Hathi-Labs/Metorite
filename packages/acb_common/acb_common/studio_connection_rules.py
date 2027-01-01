"""The words for a read of a connection of the company in a Studio app (WS-STU CONN-1, task 7421, and
CONN-3, task 7440): the ONE text.

The guide for an outside coding agent holds it: the playbook topic ``studio-app``, which is also the
``AGENTS.md`` of the kit. The file holds :data:`CONNECTION_MARKER`. ``acb_playbook.loader.parse_topic``
puts :func:`connection_section` in its place only when its caller says so, and it drops the line for each
other caller. So a reader that forgets the flag serves no word of it. The part on an "Add API"
connection (:func:`api_section`) comes after it, only with *apis* too.

Each caller asks ``studio_flags.connection_reads_on`` and ``studio_flags.api_reads_on`` for its org: the kit route of the gateway
(``routes/agent_kit.py``) and the topic gate of the edge (``agent_edge/playbook_gate.py``). Fence:
``tests/unit/test_studio_outside_kit.py``.
"""

from __future__ import annotations

#: The line of the topic ``studio-app`` that :func:`connection_section` replaces.
CONNECTION_MARKER = "<!-- studio-kit:connection-reads -->"

_SECTION = """### Read from a connected server

An app can read from an MCP server that the company added under Integrations. It reads only. A tool that changes data is refused.

1. Name the server and each tool in `app.json`. Here `erp` is the name of the server under Integrations:
   `"connections": [{"name": "mcp:erp", "as": "org"}], "actions": [{"id": "read_molds", "uses": "mcp:erp.list_molds"}]`
2. Read it with the name of the tool: `const [answer] = await door.read({action: "mcp:erp.list_molds", args: {status: "active"}})`.
3. The answer is one row: `{result: {content, structured}, truncated}`. Take the data from `result.structured`. When it is null, read the text in `result.content`. When `truncated` is true, say on the screen that the list is cut.
4. `door.read` throws when the read cannot run. Show `err.message` as it is, with a "Try again" button. Never show an empty list for a failed read. The message says what to do. For example, an admin must approve the account, or the member must wait.
5. Read once when the screen opens, and again when the member asks. Never read in a loop, because the server allows a few reads a minute.
6. Never ask for a key, and put no key in the app. The server adds the account of the company. The app never sees it.
7. After the publish, an admin approves which account the app uses, on the Approvals page of Studio. The owner of the app cannot approve it. Each viewer also needs the right to use the connection.
8. The mock door has no connected server. Keep the code that shapes the answer apart, and test it with a sample answer."""


_API_SECTION = """### Read from an API connection

An app can also read from an API that the company added with "Add API" under Integrations. The rules of the part above hold here too. These points differ.

1. Name the connection with `api:` and the operation with `integration:`. Here `acme` is the name of the connection:
   `"connections": [{"name": "api:acme", "as": "org"}], "actions": [{"id": "read_orders", "uses": "integration:acme.list_orders"}]`
2. Read it with the name of the operation: `const [answer] = await door.read({action: "integration:acme.list_orders", args: {page: "1"}})`. Send only the keys of its input schema, each as a text.
3. The answer is one row, `{result, truncated}`, and `result` is the JSON of the API. Some lists come as a table, `{orders: {columns: [...], rows: [[...]]}}`. Match each value of a row with the column of the same position.
4. The answer is never cut. When it is too large, `door.read` throws. So ask for fewer rows, and read the next page when the member asks.
5. Each read is a new request to the API, and the API has a limit for each day. Never read one record at a time in a list.
6. The list of actions shows each operation that you may name, with the keys that it takes. It shows no operation that changes data."""


def api_section() -> str:
    """The part "Read from an API connection" of the guide (CONN-3)."""
    return _API_SECTION


def connection_section() -> str:
    """The part "Read from a connected server" of the guide."""
    return _SECTION


def put_section(body: str, connections: bool, apis: bool = False) -> str:
    """*body* with the part in place of its marker, or with no marker and no blank line of it. *apis* adds
    the part on an API connection. It does nothing without *connections*."""
    if connections:
        return body.replace(CONNECTION_MARKER, connection_section() + (f"\n\n{api_section()}" if apis else ""))
    return body.replace(CONNECTION_MARKER + "\n\n", "").replace(CONNECTION_MARKER, "")
