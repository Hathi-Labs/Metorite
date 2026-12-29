"""The settings of the operator sign-in with a code and a passkey (OPC-PK-1b).

Spec: ``project-docs/specs/operator_passkey_signin.md`` §5 and §5.1. Task 7028.

``OPERATOR_PASSKEY_SIGNIN`` turns it on. **The default is off**, and then each
route of the plan does not exist.

* :func:`signin_word` reads that one word and no part. A caller that only asks
  "is this box on the new sign-in" reads it.
* :func:`signin_config` reads each part. A part with no value, or with a wrong
  value, raises :class:`SigninNotConfigured`, and a route answers **503**.

🔴 **An error names the setting and never its value**, because two of the values
are secrets and the 503 goes to a caller with no session.

This module is the ONE importer of :mod:`customer_console.operator_mail`. It
converts each value before it builds the ``MailConfig``, so the port is a number
there.

Fence: ``tests/unit/test_operator_passkey_settings.py``.
"""
from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlsplit

from customer_console import operators
from customer_console.operator_mail import (
    MailConfig,
    MailNotConfigured,
    MailRefused,
    MailSendFailed,
    send_text_mail,
)

__all__ = [
    "SETTING",
    "SigninConfig",
    "SigninNotConfigured",
    "code_secret",
    "signin_config",
    "signin_word",
]

#: ⚠️ Do not turn it on before OPC-PK-2a-i, 2a-ii, 2b, 2c and 2d are live on the
#: box. The flip ends each session of today, and until 2b no page makes a new one.
#: Until 2a-ii a deactivation removes no passkey, so the old passkey of a person
#: who comes back works again.
SETTING = "OPERATOR_PASSKEY_SIGNIN"
ORIGIN_ENV = "OPERATOR_CONSOLE_ORIGIN"
BRAND_NAME_ENV = "OPERATOR_SIGNIN_BRAND_NAME"
CODE_SECRET_ENV = "OPERATOR_CODE_SECRET"
TRANSPORT_ENV = "OPERATOR_MAIL_TRANSPORT"
FROM_ENV = "OPERATOR_MAIL_FROM"
#: The VALUE is the Resend key that the box already has (Ishaan, 2026-12-28,
#: task 7031). The deploy config fills this name from the same store secret.
RESEND_KEY_ENV = "OPERATOR_MAIL_RESEND_KEY"
SMTP_HOST_ENV = "OPERATOR_MAIL_SMTP_HOST"
SMTP_PORT_ENV = "OPERATOR_MAIL_SMTP_PORT"

CODE_SECRET_MIN_CHARS = 32

#: Which setting fills which field of the ``MailConfig``.
_MAIL_FIELD_ENV: dict[str, str] = {
    "transport": TRANSPORT_ENV,
    "sender": FROM_ENV,
    "brand_name": BRAND_NAME_ENV,
    "resend_key": RESEND_KEY_ENV,
    "smtp_host": SMTP_HOST_ENV,
    "smtp_port": SMTP_PORT_ENV,
}

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
#: A DNS name in lower case. Its last label has a letter, so an IP address is
#: not one: a browser takes no IP address as the RP ID of a passkey.
_DNS_NAME = re.compile(rf"(?=.{{1,253}}\Z)(?:{_LABEL}\.)*(?=[a-z0-9-]*[a-z]){_LABEL}")


class SigninNotConfigured(Exception):
    """A setting has no value, or a wrong value. Callers answer **503**."""

    def __init__(self, name: str) -> None:
        super().__init__(
            f"{name} has no value, or a wrong value. The sign-in is not configured"
        )
        self.name = name


def signin_word(env: Mapping[str, str] | None = None) -> Literal["off", "on", "wrong"]:
    """What :data:`SETTING` says. A word that nobody knows is ``wrong``.

    ⚠️ ``wrong`` is never ``off``. A typing error must not open the old sign-in
    on a box whose owner turned the new one on.
    """
    word = _value(env, SETTING).lower()
    if word in ("", "off"):
        return "off"
    return "on" if word == "on" else "wrong"


@dataclass(frozen=True)
class SigninConfig:
    """Each part, read and checked. One with a missing part cannot exist."""

    origin: str
    #: The host of :attr:`origin`. No setting holds it, so the two never differ.
    rp_id: str
    brand_name: str
    code_secret: bytes = field(repr=False)
    #: Who may start an EMPTY staff list. ``None`` means nobody.
    bootstrap_email: str | None
    mail: MailConfig

    def send_mail(self, *, to: str, subject: str, text: str) -> str | None:
        """Send one mail. Return ``None``, or the safe reason of the failure.

        The sender has then written the one log line, so a caller writes none.
        ⚠️ The reason ``timeout`` means "perhaps sent".
        """
        try:
            send_text_mail(self.mail, to=to, subject=subject, text=text)
        except MailRefused as exc:
            return f"refused {exc.part}"
        except MailSendFailed as exc:
            return exc.reason
        return None


def signin_config(env: Mapping[str, str] | None = None) -> SigninConfig:
    """Read each part, or raise :class:`SigninNotConfigured` for the first bad one."""
    if signin_word(env) != "on":
        raise SigninNotConfigured(SETTING)
    # ⚠️ Not `operators.admission_mode`: its error repeats the value.
    if _value(env, operators.ADMISSION_MODE_ENV).lower() != operators.REGISTRY_MODE:
        raise SigninNotConfigured(operators.ADMISSION_MODE_ENV)
    if _value(env, operators.EMAIL_OTP_ENV).lower() in operators.TRUTHY:
        raise SigninNotConfigured(operators.EMAIL_OTP_ENV)
    origin, host = _origin(env)
    secret = code_secret(env)
    if secret is None:
        raise SigninNotConfigured(CODE_SECRET_ENV)
    mail = _mail(env)
    return SigninConfig(
        origin=origin,
        rp_id=host,
        brand_name=mail.brand_name,
        code_secret=secret,
        bootstrap_email=operators.bootstrap_email(dict(_source(env))),
        mail=mail,
    )


def code_secret(env: Mapping[str, str] | None = None) -> bytes | None:
    """The secret of the hashes, or ``None``. It does not read :data:`SETTING`: a
    deactivation needs it with the sign-in off too."""
    secret = _value(env, CODE_SECRET_ENV)
    if len(secret) < CODE_SECRET_MIN_CHARS:
        return None
    return secret.encode("utf-8", "surrogateescape")


def _source(env: Mapping[str, str] | None) -> Mapping[str, str]:
    return os.environ if env is None else env


def _value(env: Mapping[str, str] | None, name: str) -> str:
    return (_source(env).get(name) or "").strip()


def _origin(env: Mapping[str, str] | None) -> tuple[str, str]:
    """The origin and its host.

    The value must be equal to what a browser sends: lower case, with no path,
    no last slash and no default port.
    """
    value = _value(env, ORIGIN_ENV)
    try:
        parts = urlsplit(value)
        host, port = parts.hostname or "", parts.port
    except ValueError:
        raise SigninNotConfigured(ORIGIN_ENV) from None
    secure = parts.scheme == "https"
    if not secure and not (parts.scheme == "http" and host == "localhost"):
        raise SigninNotConfigured(ORIGIN_ENV)
    default_port = 443 if secure else 80
    said = f"{parts.scheme}://{host}" + ("" if port is None else f":{port}")
    if value != said or port == default_port or not _DNS_NAME.fullmatch(host):
        raise SigninNotConfigured(ORIGIN_ENV)
    return value, host


def _mail(env: Mapping[str, str] | None) -> MailConfig:
    """The mail config, from typed values. An error names the setting."""
    # The two secrets and the names keep their white space, and the config
    # refuses it. A key with a line break in it is an error to see.
    raw = {name: _source(env).get(name) or "" for name in _MAIL_FIELD_ENV.values()}
    try:
        if raw[TRANSPORT_ENV] == "smtp":
            return MailConfig(
                transport="smtp",
                sender=raw[FROM_ENV],
                brand_name=raw[BRAND_NAME_ENV],
                smtp_host=raw[SMTP_HOST_ENV],
                smtp_port=_port(raw[SMTP_PORT_ENV]),
            )
        return MailConfig(
            transport=raw[TRANSPORT_ENV],
            sender=raw[FROM_ENV],
            brand_name=raw[BRAND_NAME_ENV],
            resend_key=raw[RESEND_KEY_ENV],
        )
    except MailNotConfigured as exc:
        raise SigninNotConfigured(_MAIL_FIELD_ENV[exc.name]) from None


def _port(value: str) -> int:
    """The port as a number. ``0`` is no port, and the config then refuses it."""
    return int(value) if re.fullmatch(r"[0-9]{1,5}", value) else 0
