"""CRM · the one renderer of a web form page (CRM-FORMS S3, task 4937).

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms", its
"S3 build notes" ("Plain pages", "Page and preview") and the Forms UX rows
FX-19, FX-23, FX-25, FX-30, FX-35, FX-63 and FX-69.

Two callers draw with it. ``routes/crm/public_form.py`` draws the hosted page
of ``GET /f/{token}``, and ``routes/crm/forms.py`` draws the member preview
of ``GET /crm/forms/{id}/preview`` with submit off. So the preview is the
page (Settled point 4).

**The rules of a page.**

* Each stored value is outside data. :func:`esc` escapes each value that goes
  into the HTML and into an attribute. :func:`script_json` writes the one
  inline value of the script: JSON with ``<``, ``>``, ``&``, U+2028 and
  U+2029 as escapes, so no value can close the script or start a comment.
* One script, with a nonce, and no inline handler. The script sets text with
  ``textContent`` only, never ``innerHTML``.
* :func:`page_csp`: ``default-src 'none'``, ``connect-src 'self'``,
  ``base-uri 'none'``, ``form-action 'none'``, and ``frame-ancestors`` from
  the form's allowed origins (``*`` for an empty list, FX-30 corrected). The
  preview adds ``sandbox`` and has no script.
* A ``lang``, a viewport tag, ``dir="auto"`` on each input, a label tied to
  each input, an error line for each field, and no product name.
* The honeypot input has the name ``x-hp-n``. No field key can take it,
  because a key has no ``-``, and autofill does not use it (FX-38).
* The consent notice of S4 shows under the fields of a live page and of the
  preview. The marketing box shows only when the caller gives its text. It
  is never ticked at the start, and its input name ``x-mk-n`` is reserved as
  the honeypot name is. The words come from ``form_consent.py``, and the note
  "Not read by a lawyer" never reaches the page.

**Resize** (CRM-FORMS S6, task 4939). ``C.pm`` is the target origin that
``public_form.resize_target`` picks, or null. Only with a value, and only
inside a frame (``window.parent !== window``), the script posts
``{type, token, height}`` to that origin: ``form:resize`` from a
``ResizeObserver`` on ``main``, and ``form:done`` on a 200 ``ok``. The token
comes from ``location.pathname``. The code sits in the one script with the
nonce, so the CSP does not change. A closed or paused page has no script.

**The retry key** (CRM-FORMS UX-1a, task 5011). On each page load the script
makes one key ``ID``: 24 bytes of ``crypto.getRandomValues``, each cut to one
of 64 url-safe letters, so 24 letters. Each post of the page sends it as
``idem``, and a retry after a network failure sends the same key again. The
server stores one row for a key and answers each replay with the thank-you
(``public_form`` "The retry key"). With no ``crypto``, the page sends no key
and posts as before.

The script posts JSON to the path of the page plus ``/submit``, the submit
route of the same door. The body carries ``consent: {marketing,
notice_version}``: the state of the box, and the version of the texts that
the page shows. An answer that is not 200 keeps what the visitor typed. A thank-you
redirect moves the top window when the browser lets it, and shows a plain
link too.

This module holds no SQL. Fence: ``tests/unit/test_crm_public_form.py``.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

from gateway import form_targets
from gateway.routes.crm.form_consent import BOX_NAME

#: The text of a closed form (Forms UX, Decision 1).
CLOSED_TEXT = "This form is closed."
#: The text of a paused form (Forms UX, Decision 4).
PAUSED_TEXT = "This form is not taking answers right now."

#: The input name of the honeypot. A field key has no ``-``.
HONEYPOT_NAME = "x-hp-n"

#: The words of the page that the script shows. One place, so the server
#: and the script say the same.
TEXTS: dict[str, str] = {
    "send": "Send",
    "sending": "Sending",
    "thanks": "Thank you. We got your answer.",
    "invalid": "Check the fields marked below.",
    "error": "We could not send this. Try again.",
    "network": "No connection. We keep your answers. Try again.",
    "full": "This form is full today. Please try again tomorrow.",
    "origin": "This website may not show this form.",
    "reload": "This page is old. Reload it, then send again.",
    "gone": "This form is not available.",
    "too_large": "Your answers are too long. Make them shorter.",
    "go": "Continue",
    "choose": "Choose one",
    "required": "Required",
}

#: The autofill hint of a mapped lead field.
_AUTOCOMPLETE: dict[str, str] = {
    "first_name": "given-name",
    "last_name": "family-name",
    "email": "email",
    "phone": "tel",
    "mobile": "tel",
    "organization_name": "organization",
    "website": "url",
}

_ORIGIN_RE = re.compile(r"\Ahttps://[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?(:[0-9]{1,5})?\Z")

_STYLE = (
    "*{box-sizing:border-box}"
    "body{margin:0;padding:16px;font:16px/1.5 system-ui,-apple-system,'Segoe UI',sans-serif;"
    "color:#1f2328;background:#fff}"
    "main{max-width:560px;margin:0 auto}"
    "h1{font-size:20px;margin:0 0 16px}"
    ".f{margin:0 0 16px}"
    "label{display:block;font-weight:600;margin:0 0 4px}"
    ".req{font-weight:400;color:#57606a}"
    "input[type=text],input[type=email],input[type=tel],input[type=number],input[type=date],"
    "select,textarea{width:100%;min-height:44px;padding:8px 10px;font:inherit;"
    "border:1px solid #8c959f;border-radius:6px;background:#fff;color:inherit}"
    "textarea{min-height:120px;resize:vertical}"
    ".cb{display:flex;gap:8px;align-items:center}"
    ".cb label{font-weight:400;margin:0}"
    "input[type=checkbox]{width:20px;height:20px}"
    ":focus-visible{outline:3px solid #0969da;outline-offset:2px}"
    "[aria-invalid=true]{border-color:#cf222e}"
    ".err{display:block;min-height:1em;color:#cf222e;font-size:14px}"
    "button{min-height:44px;padding:8px 20px;font:inherit;font-weight:600;border:0;"
    "border-radius:6px;background:#1f2328;color:#fff;cursor:pointer}"
    "button[disabled]{opacity:.6;cursor:default}"
    ".hp{position:absolute;left:-10000px;width:1px;height:1px;overflow:hidden}"
    ".notice{font-size:14px;color:#57606a;margin:0 0 16px}"
    "#status{margin:16px 0 0}"
)

_SCRIPT = r"""(function(){
var f=document.getElementById('form'),st=document.getElementById('status'),
btn=document.getElementById('send'),go=document.getElementById('go');
function show(m){st.textContent=m||'';}
function own(o,k){return o&&Object.prototype.hasOwnProperty.call(o,k);}
function el(p,k){return document.getElementById(p+k);}
function clear(){C.fields.forEach(function(x){var e=el('e_',x.key),i=el('f_',x.key);
if(e)e.textContent='';if(i)i.removeAttribute('aria-invalid');});}
function value(x){var i=el('f_',x.key);if(!i)return null;
return x.type==='checkbox'?i.checked:i.value;}
function fail(m){btn.disabled=false;btn.textContent=C.t.send;show(m);}
var W=window,M=document.querySelector('main'),
TK=location.pathname.replace(/\/+$/,'').split('/').pop();
function tell(t){if(!C.pm||W.parent===W||!M)return;
try{W.parent.postMessage({type:t,token:TK,height:M.offsetTop+M.offsetHeight+16},C.pm);}catch(e){}}
if(C.pm&&W.parent!==W&&M){if(W.ResizeObserver){new W.ResizeObserver(function(){tell('form:resize');}).observe(M);}
tell('form:resize');}
function key(){var a=new Uint8Array(24),s='',
h='ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_';
try{W.crypto.getRandomValues(a);}catch(e){return null;}
Array.prototype.forEach.call(a,function(b){s+=h.charAt(b%64);});return s;}
var ID=key();
function done(s,j){
if(s===200&&j&&j.ok===true){f.hidden=true;tell('form:done');
if(typeof j.redirect_url==='string'&&/^https:\/\//.test(j.redirect_url)){
go.href=j.redirect_url;go.hidden=false;show('');
try{window.top.location.href=j.redirect_url;}catch(e){}}
else{show(typeof j.message==='string'?j.message:C.t.thanks);}return;}
if(s===400&&j&&j.fields&&typeof j.fields==='object'){var first=null;
Object.keys(j.fields).forEach(function(k){var e=el('e_',k),i=el('f_',k);
if(e)e.textContent=String(j.fields[k]);
if(i){i.setAttribute('aria-invalid','true');if(!first)first=i;}});
if(first)first.focus();return fail(C.t.invalid);}
var code=j&&typeof j.error==='string'?j.error:'';
if(code==='too_fast'&&typeof j.message==='string')return fail(j.message);
fail(own(C.codes,code)?C.codes[code]:C.t.error);}
f.addEventListener('submit',function(ev){ev.preventDefault();if(btn.disabled)return;
clear();show('');var fields={};C.fields.forEach(function(x){fields[x.key]=value(x);});
var hp=document.getElementById('hp'),mk=document.getElementById('mk');
var body={fields:fields,tag:C.tag,context:C.context,hp:hp?hp.value:'',ft:C.ft,
consent:{marketing:mk?mk.checked===true:false,notice_version:C.nv}};
if(ID)body.idem=ID;
btn.disabled=true;btn.textContent=C.t.sending;
fetch(location.pathname.replace(/\/+$/,'')+'/submit',{method:'POST',headers:{'Content-Type':'application/json'},
body:JSON.stringify(body),credentials:'omit',cache:'no-store',redirect:'error'})
.then(function(r){return r.json().catch(function(){return {};})
.then(function(j){done(r.status,j);});},function(){fail(C.t.network);});});
})();"""


def esc(value: Any) -> str:
    """A value as HTML text or as a quoted attribute value."""
    return html.escape("" if value is None else str(value), quote=True)


def script_json(value: Any) -> str:
    """*value* as a JavaScript literal that is safe inside a ``<script>``."""
    out = json.dumps(value, ensure_ascii=True, separators=(",", ":"))
    return (out.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def frame_ancestors(origins: Sequence[str]) -> str:
    """The ``frame-ancestors`` source list: the allowed origins, or ``*`` for an
    empty list. A value that is not a plain https origin is left out, so no
    stored value can add a directive."""
    good = [o for o in (str(x).strip().lower() for x in origins or ()) if _ORIGIN_RE.match(o)]
    if not origins:
        return "*"
    return " ".join(good) if good else "'none'"


def page_csp(nonce: str, origins: Sequence[str], *, script: bool, preview: bool = False) -> str:
    """The CSP of a page. The preview has no script, is a sandbox, and shows
    only inside the product (``'self'``)."""
    parts = ["default-src 'none'", f"style-src 'nonce-{nonce}'", "base-uri 'none'",
             "form-action 'none'"]
    if script:
        parts += [f"script-src 'nonce-{nonce}'", "connect-src 'self'"]
    if preview:
        parts += ["frame-ancestors 'self'", "sandbox"]
    else:
        parts.append(f"frame-ancestors {frame_ancestors(origins)}")
    return "; ".join(parts)


def _head(title: str, nonce: str) -> str:
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="robots" content="noindex">'
        f"<title>{esc(title)}</title><style nonce=\"{esc(nonce)}\">{_STYLE}</style></head>"
    )


def render_message(title: str, message: str, nonce: str) -> bytes:
    """A plain page with one line of text: a closed or a paused form."""
    return (
        _head(title, nonce)
        + f'<body><main><h1>{esc(title)}</h1><p>{esc(message)}</p></main></body></html>'
    ).encode("utf-8")


def _input(field: Mapping[str, Any]) -> str:
    key = str(field.get("key") or "")
    kind = form_targets.form_type(str(field.get("type") or "text"))
    required = bool(field.get("required"))
    fid = f"f_{key}"
    attrs = [f'id="{esc(fid)}"', f'name="{esc(fid)}"', f'aria-describedby="e_{esc(key)}"']
    if required:
        attrs.append('required aria-required="true"')
    placeholder = field.get("placeholder")
    if placeholder and kind not in ("select", "checkbox"):
        attrs.append(f'placeholder="{esc(placeholder)}"')
    maps = field.get("maps_to") if isinstance(field.get("maps_to"), dict) else {}
    hint = _AUTOCOMPLETE.get(str(maps.get("field_key") or ""))
    if hint:
        attrs.append(f'autocomplete="{hint}"')
    joined = " ".join(attrs)
    if kind == "textarea":
        return f'<textarea {joined} maxlength="2000" dir="auto"></textarea>'
    if kind == "select":
        options = "".join(f'<option value="{esc(o)}">{esc(o)}</option>'
                          for o in field.get("options") or [])
        return (f'<select {joined} dir="auto"><option value="">{esc(TEXTS["choose"])}</option>'
                f"{options}</select>")
    if kind == "checkbox":
        return f'<input type="checkbox" value="1" {joined}>'
    types = {"email": "email", "phone": "tel", "number": "number", "date": "date"}
    html_type = types.get(kind, "text")
    extra = {"email": ' maxlength="254"', "phone": ' maxlength="32" inputmode="tel"',
             "number": ' step="any" inputmode="decimal"', "date": ""}.get(kind, ' maxlength="2000"')
    return f'<input type="{html_type}" {joined}{extra} dir="auto">'


def _field(field: Mapping[str, Any]) -> str:
    key = str(field.get("key") or "")
    kind = form_targets.form_type(str(field.get("type") or "text"))
    label = esc(field.get("label") or key)
    mark = f' <span class="req">({esc(TEXTS["required"])})</span>' if field.get("required") else ""
    error = f'<span class="err" id="e_{esc(key)}" role="alert"></span>'
    if kind == "checkbox":
        return (f'<div class="f"><div class="cb">{_input(field)}'
                f'<label for="f_{esc(key)}">{label}{mark}</label></div>{error}</div>')
    return (f'<div class="f"><label for="f_{esc(key)}">{label}{mark}</label>'
            f"{_input(field)}{error}</div>")


def consent_html(notice: str | None, box: str | None) -> str:
    """The marketing box and the notice. Each text is escaped. The box is
    never ticked at the start."""
    out = ""
    if box:
        out += (f'<div class="f"><div class="cb"><input type="checkbox" id="mk" '
                f'name="{BOX_NAME}" value="1"><label for="mk">{esc(box)}</label></div></div>')
    if notice:
        out += f'<p class="notice" id="notice">{esc(notice)}</p>'
    return out


def render_form(name: str, fields: Sequence[Mapping[str, Any]], nonce: str,
                config: Mapping[str, Any] | None, *, notice: str | None = None,
                box: str | None = None) -> bytes:
    """The page of a live form. *config* is the value of the script: the
    fields, ``ft``, the submit path, the tag, the context, the texts and
    ``nv``, the version of the consent texts. With no *config*, the page is
    the preview: no script, and the button is off. *notice* and *box* are
    the rendered consent texts (S4). A *box* of None shows no box."""
    body = "".join(_field(f) for f in fields) + consent_html(notice, box)
    honeypot = (
        f'<div class="hp" aria-hidden="true"><label for="hp">Leave this empty</label>'
        f'<input type="text" id="hp" name="{HONEYPOT_NAME}" tabindex="-1" autocomplete="off">'
        "</div>"
    )
    disabled = "" if config is not None else " disabled"
    page = (
        _head(name, nonce)
        + f"<body><main><h1>{esc(name)}</h1>"
        + f'<form id="form" method="post" novalidate>{body}{honeypot}'
        + f'<button type="submit" id="send"{disabled}>{esc(TEXTS["send"])}</button></form>'
        + '<p id="status" role="status" aria-live="polite"></p>'
        + f'<p><a id="go" href="#" target="_top" rel="noopener" hidden>{esc(TEXTS["go"])}</a></p>'
        + "</main>"
    )
    if config is not None:
        page += f'<script nonce="{esc(nonce)}">var C={script_json(config)};{_SCRIPT}</script>'
    return (page + "</body></html>").encode("utf-8")


__all__ = [
    "CLOSED_TEXT",
    "HONEYPOT_NAME",
    "PAUSED_TEXT",
    "TEXTS",
    "consent_html",
    "esc",
    "frame_ancestors",
    "page_csp",
    "render_form",
    "render_message",
    "script_json",
]
