"""API connections: the reviewed templates of the outside APIs (API-1).

Spec: ``project-docs/specs/api_connections.md``. Decision D228.

* ``template`` holds the grammar and the pure validator.
* ``zoho_books`` is the first template.
* ``salesforce`` names a host suffix in place of a host list (API-11).
* :data:`TEMPLATES` holds each template. Each one passes the validator when
  this package loads, so a template that breaks a rule cannot import.

This package does no I/O. It reads no setting, no environment and no
credential. The gateway routes of API-3 make the calls.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from gateway.connections.api.salesforce import SALESFORCE
from gateway.connections.api.template import ClientHosts, Template, validate
from gateway.connections.api.zoho_books import ZOHO_BOOKS
from gateway.crm_sources.zoho.auth import API_HOSTS

#: Each client that Metorite holds, with the origins of its own host list. A
#: token of a client goes only to these hosts (§2.1, §2.7).
CLIENT_HOSTS: ClientHosts = MappingProxyType({
    "zoho": frozenset(f"https://{host}" for host in API_HOSTS),
})


def _registry(*templates: Template) -> Mapping[str, Template]:
    out: dict[str, Template] = {}
    for one in templates:
        validate(one, CLIENT_HOSTS)
        if one.id in out:
            raise ValueError(f"the template id {one.id!r} is used twice")
        out[one.id] = one
    return MappingProxyType(out)


#: The T1 templates, by id.
TEMPLATES: Mapping[str, Template] = _registry(ZOHO_BOOKS, SALESFORCE)


def template(template_id: object) -> Template | None:
    """The template *template_id*, or ``None``."""
    return TEMPLATES.get(template_id) if isinstance(template_id, str) else None


def is_first_party(one: Template | None) -> bool:
    """True when *one* is a T1 template: the same object that
    :data:`TEMPLATES` holds for its id (API-4, §2.4).

    A template has no tier field, so a tier never changes
    ``connect.ops_hash``. Every other template is T2 or T3, and its text is
    third-party text. API-8 builds the T2 store, so until then only a test
    double is not T1."""
    return one is not None and TEMPLATES.get(one.id) is one


__all__ = ["CLIENT_HOSTS", "TEMPLATES", "is_first_party", "template"]
