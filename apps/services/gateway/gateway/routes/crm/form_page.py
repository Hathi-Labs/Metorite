"""CRM · the one renderer of a web form page (CRM-FORMS S3, task 4937).

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms", its
"S3 build notes" ("Plain pages", "Page and preview") and the Forms UX rows
FX-19, FX-23, FX-25, FX-30, FX-35, FX-63 and FX-69.

Two callers draw with it. ``routes/crm/public_form.py`` draws the hosted page
of ``GET /f/{token}``, and ``routes/crm/form_preview.py`` draws the member
previews with submit off. So the preview is the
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

**The look** (CRM-FORMS WF-1a and UX-6, tasks 5891 and 5016). ``form_design.py``
gives the CSS of the five looks, the colours and the logo. The page title and
the ``h1`` are the headline of the form, or its name when it has none. The
button word goes into ``C.t.send`` too, because the script puts it back after a
refused post (``public_form`` sets it). The CSP gains ``img-src data:`` only for
a page that draws a logo.

**The landing page** (WF-4 LP-1, task 5900). ``form_landing.py`` draws a form
with parts around it. :func:`render_form` hands the page over to it when the
caller gives a ``form_landing.Page``. That module calls :func:`_head`,
:func:`form_block` and :func:`script_tag`, so the form, the script and the CSP
are the ones of the plain page. With no ``landing``, the page is byte for byte
the page of before (``test_crm_form_landing.py``, the golden).

**The kit** (WF-3d, task 6093). A form with a choose-many question, a rating or
a "show only if" rule gets :data:`_KIT_STYLE` and :func:`kit_script` too. Each
other form gets the bytes of before. A choose-many question is a ``fieldset`` of
tick boxes and a rating a ``fieldset`` of five radio buttons, so each one works
with a keyboard and with no script. The HTML hides no question: the script hides
by ``C.rules``, and the server decides (``form_kit``).

**The layouts** (WF-3e, task 6094). ``form_layout.py`` holds one line, one
question at a time and the look ``picture``: their CSS and their script. A form
with none of them gets the bytes of before.

This module holds no SQL. Fences: ``tests/unit/test_crm_public_form.py`` and
``tests/unit/test_crm_form_design.py``.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from gateway import form_targets
from gateway.routes.crm import form_design, form_kit, form_layout
from gateway.routes.crm.form_consent import BOX_NAME
from gateway.routes.crm.form_layout import swap as _swap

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
    "invalid": "Check the marked fields.",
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

#: The words of the kit (WF-3d). They are no part of ``C.t``, so a page with no
#: kit question keeps its bytes.
RATING_HINT = "From 1 to 5, where 5 is best."
MANY_HINT = "Choose all that apply."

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

#: The rules of every look. ``form_design.page_css`` gives the variables, and
#: then the rules of one look. With no design, they are the plain page.
_STYLE = (
    "*{box-sizing:border-box}"
    "body{margin:0;padding:16px;font:16px/1.5 " + form_design.SANS + ";"
    "color:var(--fg);background:var(--bg)}"
    "main{max-width:560px;margin:0 auto;overflow-wrap:anywhere}"
    "h1{font-family:var(--hf);font-size:var(--hs);font-weight:var(--hw);line-height:var(--hl);"
    "letter-spacing:var(--ht);margin:0 0 24px}"
    ".intro{margin:-14px 0 24px;color:var(--mut)}"
    ".logo{display:block;max-width:min(240px,100%);max-height:56px;margin:0 0 24px}"
    ".plate{padding:8px;border-radius:8px;background:#fff}"
    ".f{margin:0 0 22px}"
    "label{display:block;font-weight:var(--lw);margin:0 0 6px}"
    ".req{font-weight:400;font-size:14px;color:var(--mut)}"
    "input[type=text],input[type=email],input[type=tel],input[type=number],input[type=date],"
    "select,textarea{width:100%;min-height:48px;padding:var(--fp);font:inherit;"
    "border:solid var(--fbd);border-width:var(--fbw);border-radius:var(--fr);"
    "background:var(--fbg);color:inherit}"
    "textarea{min-height:120px;resize:vertical;border-radius:var(--tr)}"
    ".cb{display:flex;gap:8px;align-items:center}"
    ".cb label{font-weight:400;margin:0;padding:10px 0}"
    "input[type=checkbox]{flex:none;width:20px;height:20px}"
    ":focus-visible{outline:3px solid var(--ring);outline-offset:2px}"
    "[aria-invalid=true]{border-color:var(--err)}"
    ".err{display:block;padding:6px 0 0;color:var(--err);font-size:14px;line-height:20px}"
    ".err:empty{display:none}"
    "button{min-height:50px;width:var(--bw);padding:var(--bp);font:inherit;font-weight:600;"
    "border:var(--bb);border-radius:var(--br);background:var(--mbg);color:var(--mfg);"
    "cursor:pointer}"
    "button:hover{filter:brightness(.93)}"
    "button[disabled]{opacity:.6;cursor:default;filter:none}"
    ".hp{position:absolute;left:-10000px;width:1px;height:1px;overflow:hidden}"
    ".notice{font-size:13px;color:var(--mut);margin:4px 0 20px}"
    "#status{margin:16px 0 0;color:var(--err);font-weight:600}"
    # After a post the form hides, so the thank-you is the page.
    "form[hidden]~#status{color:inherit;font-weight:400;font-size:20px;line-height:1.4}"
    "main:has(form[hidden]) .intro{display:none}"
    # The hosted page (the class ``h``) is a card on a ground. A phone and an
    # embed have neither: the form fills its frame.
    ".h{padding:24px 20px 40px}"
    "@media (min-width:640px){.h{padding:clamp(32px,8vh,88px) 24px;background:var(--pg)}"
    ".h main{max-width:600px;padding:44px 48px 36px;background:var(--bg);"
    "border:var(--cb);border-radius:var(--cr);box-shadow:var(--cs)}}"
)

#: The rules of the kit. They go to a page with a kit question only.
_KIT_STYLE = (
    ".f[hidden]{display:none}"
    ".f fieldset{min-width:0;margin:0;padding:0;border:0}"
    ".f fieldset:focus{outline:0}"
    "legend{padding:0;font-weight:var(--lw);margin:0 0 6px}"
    ".hint{margin:0 0 4px;font-size:14px;color:var(--mut)}"
    ".only{margin:0 0 8px;padding:6px 10px;font-size:14px;border-inline-start:3px solid var(--acc);"
    "background:color-mix(in srgb,var(--acc) 10%,transparent)}"
    # A rating is five boxes. The radio button lies over its box and cannot be
    # seen, so a click, a key and a screen reader all meet the real control.
    ".rate{display:flex;gap:8px;margin:8px 0 0}"
    ".rate label{position:relative;flex:1;max-width:64px;margin:0}"
    ".rate input{position:absolute;inset:0;width:100%;height:100%;margin:0;opacity:0;cursor:pointer}"
    ".rate span{display:flex;align-items:center;justify-content:center;min-height:48px;"
    "border:solid var(--fbd);border-width:var(--fbw);border-radius:min(var(--fr),12px);"
    "background:var(--fbg);font-weight:600}"
    ".rate input:hover+span{border-color:var(--acc)}"
    ".rate input:checked+span{border:3px solid var(--acc);font-weight:800;"
    "background:color-mix(in srgb,var(--acc) 16%,var(--fbg))}"
    ".rate input:focus-visible+span{outline:3px solid var(--ring);outline-offset:2px}"
    "@media (forced-colors:active){.rate input:checked+span{forced-color-adjust:none;"
    "background:Highlight;color:HighlightText}}"
    ".many label{display:flex;gap:8px;align-items:center;margin:0;padding:10px 0;font-weight:400;"
    "cursor:pointer}"
    "fieldset[aria-invalid=true] .many input{outline:2px solid var(--err);outline-offset:1px}"
    "fieldset[aria-invalid=true] .rate span{border-color:var(--err)}"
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

#: The script of an org on ``CRM_FORM_RETRY_ORGS`` (task 6096): a post that the
#: server answers with 503 ``unavailable`` goes again, twice at most, after 1 to
#: 3 seconds and then after 3 to 8. A 429 to such a post is our own traffic, so
#: the visitor reads the plain error. The body is the same, so the retry key is the same, and a post
#: that was stored after all adds nothing (UX-1a). A page with no key never
#: sends twice. The button says "Sending" for the whole time. The script of each
#: other org keeps its bytes, so :data:`_SCRIPT` stays word for word.
_POST = _SCRIPT[_SCRIPT.index("fetch(location"):]
_SCRIPT_AGAIN = _SCRIPT.replace(_POST, r"""var sent=JSON.stringify(body);(function post(left){
fetch(location.pathname.replace(/\/+$/,'')+'/submit',{method:'POST',headers:{'Content-Type':'application/json'},
body:sent,credentials:'omit',cache:'no-store',redirect:'error'})
.then(function(r){return r.json().catch(function(){return {};})
.then(function(j){if(left>0&&ID&&r.status===503&&j&&j.error==='unavailable'){var w=new Uint16Array(1);
W.crypto.getRandomValues(w);setTimeout(function(){post(left-1);},left>1?1000+w[0]%2001:3000+w[0]%5001);return;}
if(left<2&&r.status===429&&j&&j.error!=='form_full')return fail(C.t.error);
done(r.status,j);});},function(){fail(C.t.network);});})(2);});
})();""")


def kit_script(script: str) -> str:
    """*script*, the one of a plain page, for a form of the kit (WF-3d).

    It reads the answer of a choose-many question and of a rating. It hides each
    question that ``C.rules`` hides, on each change and when the browser brings
    back an old page, and it sends no answer of a hidden one. The form can be newer
    than the page. So a hidden question that the server marks shows again and
    loses its rule on this page, or the visitor could never answer it."""
    script = _swap(script, "return x.type==='checkbox'?i.checked:i.value;}",
                   """if(x.type==='multiselect')return Array.prototype.map.call(
i.querySelectorAll('input:checked'),function(b){return b.value;});
if(x.type==='rating'){var c=i.querySelector('input:checked');return c?c.value:'';}
return x.type==='checkbox'?i.checked:i.value;}
var OFF=Object.create(null);
function look(){OFF=Object.create(null);C.rules.forEach(function(r){
var s=C.fields.filter(function(x){return x.key===r[1];})[0],v=s?value(s):null;
if(OFF[r[1]]||!(v&&typeof v==='object'?v.indexOf(r[2])>=0:v===r[2]))OFF[r[0]]=true;});
C.rules.forEach(function(r){var e=el('e_',r[0]);
if(e)e.parentNode.hidden=OFF[r[0]]===true;});}""")
    script = _swap(script, "if(e)e.textContent=String(j.fields[k]);",
                   "if(e){e.textContent=String(j.fields[k]);e.parentNode.hidden=false;"
                   "if(OFF[k])C.rules=C.rules.filter(function(r){return r[0]!==k;});}")
    script = _swap(script, "if(first)first.focus();",
                   "if(first)(first.querySelector('input')||first).focus();")
    script = _swap(script, "C.fields.forEach(function(x){fields[x.key]=value(x);});",
                   "look();C.fields.forEach(function(x){if(!OFF[x.key])fields[x.key]=value(x);});")
    return _swap(script, "var ID=key();", """var ID=key();
f.addEventListener('change',look);f.addEventListener('input',look);
W.addEventListener('pageshow',look);look();""")


_KIT_SCRIPT, _KIT_SCRIPT_AGAIN = kit_script(_SCRIPT), kit_script(_SCRIPT_AGAIN)
#: Each script once more, for one question at a time (WF-3e).
_STEPS_OF: dict[str, str] = {
    s: form_layout.steps_script(s)
    for s in (_SCRIPT, _SCRIPT_AGAIN, _KIT_SCRIPT, _KIT_SCRIPT_AGAIN)}


def kit_css(fields: Sequence[Mapping[str, Any]]) -> str:
    """The rules of the kit for a form that uses it, else nothing."""
    if not form_kit.uses_kit(fields):
        return ""
    return _KIT_STYLE


def page_css(fields: Sequence[Mapping[str, Any]], look: Mapping[str, Any], *,
             picture: bool = False) -> str:
    """The rules that only this form needs: the kit, the layout and the picture."""
    return kit_css(fields) + form_layout.css(look, fields, picture=picture)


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


def page_csp(nonce: str, origins: Sequence[str], *, script: bool, preview: bool = False,
             image: bool = False) -> str:
    """The CSP of a page. The preview has no script, is a sandbox, and shows
    only inside the product (``'self'``). *image* is True only for a page that
    draws a logo, and then the page may show a ``data:`` image."""
    parts = ["default-src 'none'", f"style-src 'nonce-{nonce}'", "base-uri 'none'",
             "form-action 'none'"]
    if image:
        parts.append("img-src data:")
    if script:
        parts += [f"script-src 'nonce-{nonce}'", "connect-src 'self'"]
    if preview:
        parts += ["frame-ancestors 'self'", "sandbox"]
    else:
        parts.append(f"frame-ancestors {frame_ancestors(origins)}")
    return "; ".join(parts)


def _head(title: str, nonce: str, design: Mapping[str, Any], *, preview: bool = False,
          image: bool = False, css: str = "", tags: str = "") -> str:
    """The head of a page. The app shows the preview in an ``srcdoc`` frame,
    which has no response header, so the preview says its CSP in a tag too.
    *css* comes last, and *tags* are more ``<meta>`` tags. The caller escapes
    each value in them (``form_landing``)."""
    meta = ""
    if preview:
        policy = (f"default-src 'none'; style-src 'nonce-{nonce}'; base-uri 'none'; "
                  "form-action 'none'" + ("; img-src data:" if image else ""))
        meta = f'<meta http-equiv="Content-Security-Policy" content="{esc(policy)}">'
    first = form_design.page_css(design, opaque=preview)
    # The button of a preview is off. It keeps its colour, because the member
    # picks that colour here.
    off = "button[disabled]{opacity:1}" if preview else ""
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8">{meta}{tags}'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="robots" content="noindex">'
        f"<title>{esc(title)}</title><style nonce=\"{esc(nonce)}\">{first}{_STYLE}"
        f"{form_design.look_css(design)}{off}{css}</style></head>"
    )


def _title(title: str, design: Mapping[str, Any], logo: form_design.Logo | None = None) -> str:
    """The logo, the headline and the line under it. Each text is escaped."""
    out = ""
    if logo is not None:
        cls = "logo plate" if logo.plate else "logo"
        out += f'<img class="{cls}" src="{esc(logo.src)}" alt="{esc(logo.alt)}">'
    turn = ' dir="auto"' if design.get("headline") else ""
    out += f"<h1{turn}>{esc(title)}</h1>"
    if design.get("intro"):
        out += f'<p class="intro" dir="auto">{esc(design["intro"])}</p>'
    return out


def _ground(embedded: bool, *, picture: bool = False) -> str:
    """The class of the hosted page. An embed has none, so it shows no card
    and no ground in the page of somebody else. ``pic`` is the look of a
    *picture* (WF-3e)."""
    names = " ".join(n for n in ("" if embedded else "h", "pic" if picture else "") if n)
    return f' class="{names}"' if names else ""


def send_word(design: Mapping[str, Any]) -> str:
    """The words of the button."""
    return str(design.get("button") or TEXTS["send"])


def render_message(name: str, message: str, nonce: str,
                   design: Mapping[str, Any] | None = None, *,
                   embedded: bool = False) -> bytes:
    """A plain page with one line of text: a closed or a paused form. It has
    the look and the headline of the form, and no logo and no intro."""
    look = design or {}
    title = form_design.headline(look, name)
    return (
        _head(title, nonce, look)
        + f'<body{_ground(embedded)}><main><h1>{esc(title)}</h1><p>{esc(message)}</p></main>'
        + '</body></html>'
    ).encode()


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


def _wide(fields: Sequence[Mapping[str, Any]]) -> list[bool]:
    """Which fields take a whole row of two columns: a long text, a tick box,
    and a field that would stand alone in its row."""
    kinds = [form_targets.form_type(str(f.get("type") or "text")) in ("textarea", "checkbox",
                                                                      *form_kit.TYPES)
             for f in fields]
    out = list(kinds)
    left = True
    for i, whole in enumerate(kinds):
        if whole:
            left = True
        elif left and (i + 1 == len(kinds) or kinds[i + 1]):
            out[i] = True
        else:
            left = not left
    return out


def _group(field: Mapping[str, Any], cls: str, label: str, error: str, only: str) -> str:
    """A choose-many question or a rating: a ``fieldset`` whose legend is the
    question. A keyboard reaches each choice."""
    key = esc(field.get("key") or "")
    many = form_kit.kind_of(field) == form_kit.CHOOSE_MANY
    if many:
        kind, name, hint, box = "checkbox", "group", MANY_HINT, "many"
        values = [str(o) for o in field.get("options") or []]
    else:
        kind, name, hint, box = "radio", "radiogroup", RATING_HINT, "rate"
        values = [str(n) for n in form_kit.SCALE]
    need = ' aria-required="true"' if field.get("required") and not many else ""
    turn = ' dir="auto"' if many else ""
    choices = "".join(
        f'<label{turn}><input type="{kind}" name="f_{key}" value="{esc(v)}">'
        f"<span>{esc(v)}</span></label>" for v in values)
    return (f'<div class="{cls}">{only}<fieldset id="f_{key}" role="{name}" tabindex="-1"{need} '
            f'aria-describedby="h_{key} e_{key}"><legend>{label}</legend>'
            f'<p class="hint" id="h_{key}">{hint}</p><div class="{box}">{choices}</div>'
            f"</fieldset>{error}</div>")


def _only(rule: str | None, nth: str | None = None) -> str:
    """The lines of a preview that say when the question shows, and its place in
    a form of steps. A visitor never sees them."""
    return ((f'<p class="nth">{esc(nth)}</p>' if nth else "")
            + (f'<p class="only" dir="auto">{esc(rule)}</p>' if rule else ""))


def _field(field: Mapping[str, Any], *, wide: bool = False, rule: str | None = None,
           nth: str | None = None) -> str:
    """One field with its label and its error line. A *wide* field takes the
    whole row of two columns (the class ``w``). *rule* and *nth* are the lines
    of :func:`_only`, for a preview."""
    key = str(field.get("key") or "")
    kind = form_targets.form_type(str(field.get("type") or "text"))
    cls = "f w" if wide else "f"
    label = esc(field.get("label") or key)
    mark = f' <span class="req">({esc(TEXTS["required"])})</span>' if field.get("required") else ""
    error = f'<span class="err" id="e_{esc(key)}" role="alert"></span>'
    only = _only(rule, nth)
    if kind in form_kit.TYPES:
        return _group(field, cls, f"{label}{mark}", error, only)
    if kind == "checkbox":
        return (f'<div class="{cls}">{only}<div class="cb">{_input(field)}'
                f'<label for="f_{esc(key)}">{label}{mark}</label></div>{error}</div>')
    return (f'<div class="{cls}">{only}<label for="f_{esc(key)}">{label}{mark}</label>'
            f"{_input(field)}{error}</div>")


def consent_html(notice: str | None, box: str | None, *, two: bool = False) -> str:
    """The marketing box and the notice. Each text is escaped. The box is
    never ticked at the start."""
    out = ""
    if box:
        out += (f'<div class="{"f w" if two else "f"}"><div class="cb"><input type="checkbox" id="mk" '
                f'name="{BOX_NAME}" value="1"><label for="mk">{esc(box)}</label></div></div>')
    if notice:
        out += f'<p class="notice" id="notice">{esc(notice)}</p>'
    return out


class Picture(Protocol):
    """A ``form_pictures.Picture``. *src* is its ``data:`` value."""

    src: str


class LandingPage(Protocol):
    """A ``form_landing.Page``. That module imports this one, so this one
    names its shape only."""

    def draw(self, name: str, fields: Sequence[Mapping[str, Any]], nonce: str,
             config: Mapping[str, Any] | None, *, notice: str | None, box: str | None,
             design: Mapping[str, Any] | None, logo: form_design.Logo | None) -> bytes: ...


def render_form(name: str, fields: Sequence[Mapping[str, Any]], nonce: str,
                config: Mapping[str, Any] | None, *, notice: str | None = None,
                box: str | None = None, design: Mapping[str, Any] | None = None,
                logo: form_design.Logo | None = None, embedded: bool = False,
                landing: LandingPage | None = None, picture: Picture | None = None) -> bytes:
    """The page of a live form. *config* is the value of the script: the
    fields, ``ft``, the submit path, the tag, the context, the texts and
    ``nv``, the version of the consent texts. With no *config*, the page is
    the preview: no script, and the button is off. *notice* and *box* are
    the rendered consent texts (S4). A *box* of None shows no box. *design*
    is a value of ``form_design.design_of``, and *logo* of
    ``form_design.read_logo``. *embedded* is True in a frame of a website.
    *landing* draws the form as a landing page. *picture* is the one of the look
    ``picture``, and a landing page has none of it. The
    page of a draft can hold any text, so a letter that UTF-8 has not becomes
    ``?``."""
    if landing is not None:
        return landing.draw(name, fields, nonce, config, notice=notice, box=box, design=design,
                            logo=logo)
    look = design or {}
    title = form_design.headline(look, name)
    inner = (_title(title, look, logo)
             + form_block(fields, look, live=config is not None, notice=notice, box=box))
    if picture is not None:
        inner = (f'<div class="shot"><img src="{esc(picture.src)}" '
                 f'alt="{esc(look.get("picture_alt"))}"></div><div class="side">{inner}</div>')
    return (
        _head(title, nonce, look, preview=config is None,
              image=logo is not None or picture is not None,
              css=page_css(fields, look, picture=picture is not None))
        + f"<body{_ground(embedded, picture=picture is not None)}><main>{inner}"
        + f"</main>{script_tag(nonce, config)}</body></html>"
    ).encode("utf-8", "replace")


def form_block(fields: Sequence[Mapping[str, Any]], look: Mapping[str, Any], *, live: bool,
               notice: str | None = None, box: str | None = None) -> str:
    """The form of a page, with the line of its state and the link after a
    post. With *live* False the button is off."""
    two, line = form_layout.two_columns(look), form_layout.line(look)
    wide = (_wide(fields) if two else [form_layout.whole_row(f) for f in fields] if line
            else [False] * len(fields))
    names = {str(f.get("key")): str(f.get("label") or f.get("key")) for f in fields}
    said = {} if live else {key: f'Shows only if "{names[source]}" is "{choice}".'
                            for key, source, choice in form_kit.rules(fields)}
    nth: list[str | None] = [None] * len(fields)
    if not live and form_layout.steps(look, fields):
        nth = [form_layout.AT.format(n=n, all=len(fields)) for n in range(1, len(fields) + 1)]
        nth[0] = f"{nth[0]}. {form_layout.PREVIEW_STEPS}"
    body = "".join(_field(f, wide=w, rule=said.get(str(f.get("key"))), nth=n)
                   for f, w, n in zip(fields, wide, nth, strict=True))
    consent = consent_html(notice, box, two=two or line)
    honeypot = (
        f'<div class="hp" aria-hidden="true"><label for="hp">Leave this empty</label>'
        f'<input type="text" id="hp" name="{HONEYPOT_NAME}" tabindex="-1" autocomplete="off">'
        "</div>"
    )
    disabled = "" if live else " disabled"
    send = f'<button type="submit" id="send"{disabled}>{esc(send_word(look))}</button>'
    # In one line, the button stands beside the questions. The eye, the Tab key
    # and a screen reader then meet the consent texts after it, in one order.
    tail = f"{honeypot}{send}{consent}" if line else f"{consent}{honeypot}{send}"
    return (
        f'<form id="form" method="post" novalidate>{body}{tail}</form>'
        '<p id="status" role="status" aria-live="polite"></p>'
        f'<p><a id="go" href="#" target="_top" rel="noopener" hidden>{esc(TEXTS["go"])}</a></p>'
    )


def script_tag(nonce: str, config: Mapping[str, Any] | None) -> str:
    """The one script of a live page, or nothing for a preview."""
    if config is None:
        return ""
    if config.get("kit"):
        script = _KIT_SCRIPT_AGAIN if config.get("again") else _KIT_SCRIPT
    else:
        script = _SCRIPT_AGAIN if config.get("again") else _SCRIPT
    if config.get("s"):
        script = _STEPS_OF[script]
    return f'<script nonce="{esc(nonce)}">var C={script_json(config)};{script}</script>'


__all__ = [
    "CLOSED_TEXT",
    "HONEYPOT_NAME",
    "PAUSED_TEXT",
    "TEXTS",
    "consent_html",
    "esc",
    "form_block",
    "frame_ancestors",
    "page_csp",
    "render_form",
    "render_message",
    "script_json",
    "script_tag",
    "send_word",
]
