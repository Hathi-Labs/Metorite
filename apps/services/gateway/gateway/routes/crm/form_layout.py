"""CRM · the layouts of a web form page (CRM-FORMS WF-3e, task 6094).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-3e build
notes". Keys: ``design.layout``, ``design.picture`` (``form_design``). Epic 4933.

``form_page`` draws each page with this module. It holds no SQL and no flag.

* ``line``: the questions and the button stand in one row on a wide screen, with
  the marketing box and the notice under it. The HTML keeps the order of each
  form, so on a phone, for Tab and for a screen reader, Send comes last.
* ``steps``: one question at a time, with Back and Next. **The script makes it.**
  The HTML is the whole form, so a page with no script shows each question. The
  last question shows the marketing box, the notice and Send.
* The look ``picture``: a photo beside the form, or over it on a phone.

**The steps.** Next asks for an answer that is required, as the server does after
Send. The server still decides. After a refused post, the page goes to the first
question that the server marked. A question that a rule of the kit hides is no
step. Enter is Next until the last question. A form with a rule shows no number,
because an answer changes how many questions there are.

**The popup** (:func:`popup_script`). ``embed.js`` opens the form in a dialog and
sends ``popup=1``. An Escape in the frame does not reach the website, so the page
tells it with ``form:close``.

No stored value reaches the CSS or the script. :func:`steps_config` gives the keys
of the questions, and ``form_page.script_json`` writes them.

Fences: ``tests/unit/test_crm_form_layout.py`` and ``e2e/crm-form-layouts.spec.ts``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from gateway import form_targets
from gateway.routes.crm import form_kit

#: The words of the steps. They are no part of ``form_page.TEXTS``, so a page
#: with no steps keeps its bytes.
NEXT, BACK = "Next", "Back"
AT = "Question {n} of {all}"
#: The line of a preview, over its first question.
PREVIEW_STEPS = "Visitors see one question at a time."


def preview_lines(fields: Sequence[Mapping[str, Any]]) -> list[str | None]:
    """The line of each question in the preview of a form of steps."""
    words = "Question {n}" if form_kit.rules(fields) else AT
    out = [words.format(n=n, all=len(fields)) for n in range(1, len(fields) + 1)]
    return [f"{out[0]}. {PREVIEW_STEPS}", *out[1:]]


def steps(design: Mapping[str, Any], fields: Sequence[Mapping[str, Any]]) -> bool:
    """True when the form asks one question at a time. One question has no steps."""
    return design.get("layout") == "steps" and len(fields) > 1


def line(design: Mapping[str, Any]) -> bool:
    """True when the questions stand in one row."""
    return design.get("layout") == "line"


def two_columns(design: Mapping[str, Any]) -> bool:
    """True for two columns. A layout of this module takes their place."""
    return design.get("columns") == 2 and not (
        line(design) or design.get("layout") == "steps")


def whole_row(field: Mapping[str, Any]) -> bool:
    """True for a question that fills a row of ``line``: it is high, not short."""
    kind = form_targets.form_type(str(field.get("type") or "text"))
    return kind in ("textarea", "checkbox", *form_kit.TYPES)


def steps_config(fields: Sequence[Mapping[str, Any]], need: str) -> dict[str, Any]:
    """The value ``C.s`` of the script. *need* is the words of the server for a
    required question with no answer."""
    return {"next": NEXT, "back": BACK, "at": AT, "need": need,
            "req": [str(f.get("key")) for f in fields if f.get("required")]}


# ── The style ───────────────────────────────────────────────────────────────

#: A form with ``hidden`` is sent, so each rule leaves it alone.
LINE_STYLE = (
    "main,.h main{max-width:920px}"
    "@media (min-width:560px){form:not([hidden]){display:flex;flex-wrap:wrap;"
    "align-items:flex-start;column-gap:12px}"
    "form .f{flex:1 1 170px;min-width:0}form .w,form .notice{flex:1 0 100%}"
    "form .last,form .notice{order:1}"
    # The button starts where a box starts: under one line of label.
    "#send{flex:none;width:auto;min-height:48px;margin:calc(1.5em + 6px) 0 12px}}"
)

STEPS_STYLE = (
    ".off{display:none!important}"
    "#step{margin:0 0 22px}"
    "#step p{margin:0 0 8px;font-size:14px;color:var(--mut)}"
    "#step b{display:block;height:4px;border-radius:2px;overflow:hidden;"
    "background:color-mix(in srgb,var(--fg) 16%,transparent)}"
    "#step i{display:block;height:100%;background:var(--acc)}"
    "@media (forced-colors:active){#step i{forced-color-adjust:none;background:Highlight}}"
    "#nav{display:flex;flex-wrap:wrap;gap:12px}"
    "#nav button{width:auto}#nav #next,#nav #send{margin-inline-start:auto}"
    "#nav #back{background:transparent;color:inherit;border:1px solid var(--fbd)}"
    # A preview has no script, so it shows each question with its number.
    ".nth{margin:0 0 8px;padding:8px 0 0;border-top:2px solid var(--acc);font-size:14px;"
    "color:var(--mut)}"
)

#: The look ``picture``. It comes last, so it wins over the card and the columns.
#: An embed has no ``vh``: the frame follows the height of the page.
PICTURE_STYLE = (
    ".pic,.h.pic{padding:0;background:var(--bg)}"
    ".pic main,.h.pic main{display:grid;max-width:none;padding:0;border:0;border-radius:0;"
    "box-shadow:none}"
    ".shot img{display:block;width:100%;height:clamp(150px,44vw,280px);object-fit:cover}"
    ".side{width:100%;min-width:0;padding:24px 20px 32px}"
    "@media (min-width:720px){.pic main{grid-template-columns:minmax(0,2fr) minmax(0,3fr)}"
    ".shot{position:relative}.shot img{position:absolute;top:0;left:0;height:100%}"
    ".side{padding:40px 44px}"
    # The frame of an embed is 16 px higher than its page (``form:resize``).
    ".pic:not(.h) .shot img{height:calc(100% + 16px)}"
    # The hosted page: the photo is as high as the screen and stays there.
    ".h.pic main{min-height:100vh;grid-template-columns:minmax(0,1fr) minmax(0,1fr)}"
    ".h.pic .shot img{position:sticky;height:100vh}"
    ".h.pic .side{align-self:center;justify-self:center;max-width:680px;padding:56px 48px}}"
)


def css(design: Mapping[str, Any], fields: Sequence[Mapping[str, Any]], *,
        picture: bool = False) -> str:
    """The rules of the layout of a form, or nothing. Each one is a constant."""
    return ((LINE_STYLE if line(design) else "")
            + (STEPS_STYLE if steps(design, fields) else "")
            + (PICTURE_STYLE if picture else ""))


# ── The script ──────────────────────────────────────────────────────────────


def swap(script: str, old: str, new: str) -> str:
    """*script* with *old* once as *new*. A change of the script that the caller
    does not know stops the import, and not a visitor."""
    if script.count(old) != 1:
        raise RuntimeError("the script of the page does not fit")
    return script.replace(old, new)


_SUBMIT = "f.addEventListener('submit',function(ev){ev.preventDefault();if(btn.disabled)return;"
_FOCUS = "if(first)first.focus();"
_FOCUS_KIT = "if(first)(first.querySelector('input')||first).focus();"

#: It comes before the listener of the post, so it can stop it.
_STEPS = r"""var S=C.s,Q='',many=C.rules&&C.rules.length,stp=document.createElement('div'),say=document.createElement('p'),
trk=document.createElement('b'),bar=document.createElement('i'),nav=document.createElement('div');
function mk(id,t){var b=document.createElement('button');b.type='button';b.id=id;b.textContent=t;
nav.appendChild(b);return b;}
var bk=mk('back',S.back),nx=mk('next',S.next);
function part(k){var e=el('e_',k);return e?e.parentNode:null;}
function list(){return C.fields.filter(function(x){var p=part(x.key);return p&&!p.hidden;});}
function at(l){for(var i=0;i<l.length;i++)if(l[i].key===Q)return i;return 0;}
function off(e,no){if(e)e.classList.toggle('off',no);}
function paint(){var l=list(),n=at(l),end=n>=l.length-1;Q=l.length?l[n].key:'';
C.fields.forEach(function(x){off(part(x.key),x.key!==Q);});
var mb=document.getElementById('mk');off(mb&&mb.closest('.f'),!end);
off(document.getElementById('notice'),!end);off(btn,!end);
bk.hidden=n<1;nx.hidden=end;stp.hidden=l.length<2;
var m=S.at.replace('{n}',n+1).replace('{all}',l.length);if(!many&&say.textContent!==m)say.textContent=m;
bar.style.width=(l.length?(n+1)/l.length*100:0)+'%';}
function to(k){Q=k;paint();var i=el('f_',k);if(i)(i.querySelector('input')||i).focus();}
function blank(x){var v=value(x);
return !v||(typeof v==='string'?!v.trim():typeof v==='object'&&!v.length);}
function next(){var l=list(),n=at(l),x=l[n],e=el('e_',x.key),i=el('f_',x.key),
no=S.req.indexOf(x.key)>=0&&blank(x);
e.textContent=no?S.need:'';if(!i)return;
if(no){i.setAttribute('aria-invalid','true');to(x.key);return;}
i.removeAttribute('aria-invalid');show('');if(l[n+1])to(l[n+1].key);}
bk.addEventListener('click',function(){var l=list(),n=at(l);show('');if(n>0)to(l[n-1].key);});
nx.addEventListener('click',next);
f.addEventListener('submit',function(ev){if(nx.hidden)return;
ev.preventDefault();ev.stopImmediatePropagation();next();});
f.addEventListener('keydown',function(ev){if(ev.key!=='Enter'||ev.isComposing||nx.hidden||
ev.target.tagName!=='INPUT')return;ev.preventDefault();next();});
f.addEventListener('change',paint);f.addEventListener('input',paint);
W.addEventListener('pageshow',paint);
stp.id='step';nav.id='nav';say.hidden=!!many;say.setAttribute('aria-live','polite');trk.setAttribute('aria-hidden','true');
trk.appendChild(bar);stp.appendChild(say);stp.appendChild(trk);
f.insertBefore(stp,f.firstChild);f.appendChild(nav);nav.appendChild(btn);paint();
"""


def steps_script(script: str) -> str:
    """*script*, the one of a plain page or of the kit, one question at a time."""
    focus = _FOCUS_KIT if _FOCUS_KIT in script else _FOCUS
    script = swap(script, focus, "if(first)to(first.id.slice(2));")
    return swap(script, _SUBMIT, _STEPS + _SUBMIT)


_KEY = "var ID=key();"


def popup_script(script: str) -> str:
    """*script*, in the dialog of a website: Escape asks the website to close it."""
    return swap(script, _KEY, _KEY + """
W.addEventListener('keydown',function(e){
if(e.key==='Escape'&&!e.defaultPrevented&&!e.isComposing)tell('form:close');});""")


__all__ = ["AT", "BACK", "NEXT", "PICTURE_STYLE", "PREVIEW_STEPS", "css", "line",
           "popup_script", "preview_lines", "steps",
           "steps_config", "steps_script", "swap", "two_columns", "whole_row"]
