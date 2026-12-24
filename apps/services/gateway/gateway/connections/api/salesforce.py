"""The Salesforce template: a host for each customer (API-11, D228).

Spec: ``project-docs/specs/api_connections.md`` §2.13. Task 4596.

* **Hosts.** A Salesforce org answers on its own My Domain host, such as
  ``acme.my.salesforce.com``. So the template names the host suffix
  ``.my.salesforce.com`` and no host list. ``template.suffix_host`` is the
  one rule of the host. It runs at the connect, at each call and at each
  token request, before the secret goes.
* **Sign-in.** OAuth client credentials, with the customer's own External
  Client App. Metorite holds no Salesforce client and no Salesforce secret.
  The answer has no refresh token, so the gateway asks for a new token with
  the sealed client id and secret (``api_egress.refresher``).
* **Reads only.** Each op is class A, at the API version ``v62.0``. No op
  has ``Paging``, because the list ops page by an offset. Each count takes
  1 to 49 (``bounds``). There is no free SOQL op: a free query opens every
  field to the model, and the closed shape grammar refuses it.
* **Context.** None. The host names the org.

The connection reads what the Run As user of the app can read.
"""

from __future__ import annotations

from gateway.connections.api.template import (
    HOST_SUFFIXES,
    Limits,
    Operation,
    SignIn,
    Template,
)

#: The API version of each path.
API_VERSION = "v62.0"

#: The revoke path on the checked host. The disconnect and a reconnect revoke
#: the access token there (§2.13, SF9).
REVOKE_PATH = "/services/oauth2/revoke"

#: The test read of the connect step: one recent record (§2.13).
TEST_READ_OP = "list_recent"
TEST_READ_ARGS = {"limit": "1"}

_BASE = f"/services/data/{API_VERSION}"

#: The shapes of §2.13.
_OBJECT = r"[A-Za-z0-9_]{1,80}"
_RECORD_ID = r"[A-Za-z0-9]{15,18}"
_WORD = r"[A-Za-z0-9_\-]{2,64}"
_OFFSET = r"[0-9]{1,4}"

#: A count takes 0 to 49 by its shape (the closed grammar has no number
#: bound). ``template.build`` refuses 0, by the bound of the op.
_COUNT = r"[1-4]{0,1}[0-9]{1}"
_MOST = 49

SALESFORCE = Template(
    id="salesforce",
    label="Salesforce",
    summary="The records of the company in Salesforce: accounts, contacts, leads, opportunities and their list views.",
    hosts=(),
    host_suffix=HOST_SUFFIXES[0],
    sign_in=SignIn(kind="client_credentials", header="Authorization", scheme="Bearer",
                   token_path="/services/oauth2/token"),
    context=(),
    operations=(
        Operation(
            name="list_recent",
            method="GET",
            path=f"{_BASE}/recent",
            cls="A",
            title="List the records that the user saw or changed most recently.",
            query=(("limit", _COUNT),),
            bounds=(("limit", _MOST),),
        ),
        Operation(
            name="search_records",
            method="GET",
            path=f"{_BASE}/parameterizedSearch",
            cls="A",
            title="Find records by one word, in one object type or in all of them.",
            query=(("q", _WORD), ("sobject", _OBJECT), ("overallLimit", _COUNT)),
            bounds=(("overallLimit", _MOST),),
        ),
        Operation(
            name="get_record",
            method="GET",
            path=f"{_BASE}/sobjects/{{object}}/{{record_id}}",
            cls="A",
            title="Read one record of an object type, by its id.",
            path_shapes=(("object", _OBJECT), ("record_id", _RECORD_ID)),
        ),
        Operation(
            name="list_views",
            method="GET",
            path=f"{_BASE}/sobjects/{{object}}/listviews",
            cls="A",
            title="List the list views of an object type.",
            path_shapes=(("object", _OBJECT),),
            query=(("limit", _COUNT), ("offset", _OFFSET)),
            bounds=(("limit", _MOST),),
        ),
        Operation(
            name="view_results",
            method="GET",
            path=f"{_BASE}/sobjects/{{object}}/listviews/{{view_id}}/results",
            cls="A",
            title="Read the rows of one list view.",
            path_shapes=(("object", _OBJECT), ("view_id", _RECORD_ID)),
            query=(("limit", _COUNT), ("offset", _OFFSET)),
            bounds=(("limit", _MOST),),
        ),
    ),
    # §2.13: 100 calls a minute, and the Developer Edition cap of 15000 calls
    # a day. The daily budget is half (§2.3).
    limits=Limits(per_minute=100, per_day=15000),
)

__all__ = ["API_VERSION", "REVOKE_PATH", "SALESFORCE", "TEST_READ_ARGS", "TEST_READ_OP"]
