// The embed script of a web form: the SOURCE (CRM-M10 S6, task 4939, and WF-3e, task 6094).
//
// The gateway serves `public/embed/form.js` as `/f/embed.js`. That file is this one,
// made small by `node scripts/build-embed.mjs`. Run it after each edit here.
// `embedScript.test.ts` fails when the two differ, or when the small one has
// 3,072 bytes or more.
//
// A line with no `data-show` draws the form where the line stands. Its result must
// never change. `data-show="popup"` and `data-show="tab"` draw a button that opens
// the form in a dialog:
//
// * Each style goes through the style object of an element. So a page with a strict
//   `style-src` shows it, with no exception for us.
// * The button and the dialog are in a shadow root. Its element takes
//   `all:initial!important`. So the CSS of the page and ours never meet.
// * The form loads on the first open, and it stays. A person who closes it and
//   opens it again finds the answers.
// * `form:close` comes from the form, for an Escape inside the frame.
// * `min-width` and `min-height` beat the `max-width` and `max-height` that a
//   browser gives a dialog.
// * A browser with no <dialog> shows the form where the line stands.
(function () {
  const d = document, w = window, l = w.location, MARK = "data-form-frame";
  const get = (e, k) => e.getAttribute(k), set = (e, k, v) => e.setAttribute(k, v);
  let s = d.currentScript;
  // A line that a page adds late has no `currentScript`: take the last one that did not run.
  if (!s) for (const e of d.getElementsByTagName("script")) if (get(e, "data-form") && !get(e, MARK)) s = e;
  const token = s && get(s, "data-form"), src = s && s.src;
  if (!token || !/^[A-Za-z0-9_-]{8,64}$/.test(token)) return;
  set(s, MARK, "1");
  const show = get(s, "data-show");
  const side = show === "tab", pop = /^(popup|tab)$/.test(show) && w.HTMLDialogElement;
  const others = d.getElementsByTagName(pop ? "form-" + show : "iframe");
  for (const e of others) if (get(e, MARK) === token) return;
  if (!/^https?:\/\/[^\/?#]/i.test(src)) return;
  const origin = new URL(src).origin, q = [], utm = [];
  const add = (k, v, also) => {
    if (v) try {
      v = v.slice(0, 500);
      if (/[\uD800-\uDBFF]$/.test(v)) v = v.slice(0, -1);
      q.push(v = k + "=" + encodeURIComponent(v));
      if (also) also.push(v);
    } catch (err) {}
  };
  const make = (name, css, label) => {
    const e = d.createElement(name);
    e.style.cssText = css;
    if (label) set(e, "aria-label", label);
    return e;
  };
  let path = get(s, "data-page-path"), ref;
  if (!/^\/[A-Za-z0-9_\/-]{0,40}$/.test(path)) path = "/f";
  for (let k of ["source", "medium", "campaign", "term", "content"]) add(k = "utm_" + k, new URLSearchParams(l.search).get(k), utm);
  try {
    ref = new URL(d.referrer);
    ref = /^https?:/.test(ref.protocol) && ref.origin + ref.pathname;
  } catch (err) {}
  add("page_url", l.origin + l.pathname + (utm.length ? "?" + utm.join("&") : ""));
  add("referrer", ref);
  add("origin", l.origin);
  const tag = get(s, "data-tag");
  if (/^[a-z0-9][a-z0-9_-]{0,39}$/.test(tag)) add("tag", tag);
  q.push(pop ? "embed=1&popup=1" : "embed=1");
  const title = get(s, "data-title") || "Form", url = origin + path + "/" + token + "?" + q.join("&");
  const f = make("iframe", "width:100%;border:0;display:block;height:420px" + (pop ? ";background:#fff" : ""));
  set(f, "loading", "lazy");
  set(f, "title", title);
  let box = f, shut;
  if (pop) {
    const page = d.documentElement.style;
    box = make("form-" + show, "all:initial!important");
    const b = make("button", "border:0;border-radius:8px;padding:14px;cursor:pointer;font:16px sans-serif;background:" + (get(s, "data-color") || "#222") + ";color:" + (get(s, "data-ink") || "#fff") + (side ? ";position:fixed;right:0;top:" + 25 * (others.length + 1) + "vh;max-height:24vh;writing-mode:vertical-rl;z-index:2147483647" : ""));
    b.textContent = title;
    set(b, "aria-haspopup", "dialog");
    const g = make("dialog", "min-width:100%;min-height:100%;box-sizing:border-box;border:0;padding:8px max(8px,50% - 360px);background:#000a;overscroll-behavior:contain", title);
    const x = make("button", "position:sticky;top:0;display:block;margin:0 0 8px auto;width:3pc;height:3pc;border:0;border-radius:50%;background:#fff;color:#000;font-size:24px", "Close");
    x.textContent = "\u00d7";
    let was, on;
    b.onclick = () => {
      if (!f.src) f.src = url;
      b.focus(); // Safari gives a clicked button no focus, so Close would lose the place.
      g.showModal();
    };
    shut = () => g.close();
    x.onclick = shut;
    // Back leaves the page that the dialog is of.
    w.addEventListener("popstate", shut);
    // The page scrolls only while the dialog has no size. A router can take an open
    // dialog out of the page, and then no `close` comes. But its size goes to 0.
    new ResizeObserver(() => {
      if (g.offsetWidth) {
        if (!on) was = page.overflow;
        page.setProperty("overflow", "hidden", "important");
      } else page.overflow = was;
      on = g.offsetWidth;
    }).observe(g);
    g.append(x, f);
    box.attachShadow({ mode: "open" }).append(b, g);
  } else f.src = url;
  set(box, MARK, token);
  // A button in the <head> would never show.
  if (pop && (side || s.parentNode === d.head)) (d.body || d.documentElement).append(box);
  else s.parentNode.insertBefore(box, s.nextSibling);
  w.addEventListener("message", (e) => {
    const m = e.data || {}, h = m.height;
    if (e.origin !== origin || e.source !== f.contentWindow || m.token !== token) return;
    if (m.type === "form:resize") {
      if (Number.isFinite(h)) f.style.height = Math.min(6000, Math.max(120, h)) + "px";
    } else if (m.type === "form:done") {
      w.dispatchEvent(new CustomEvent(m.type, { detail: { token } }));
    } else if (shut && m.type === "form:close") shut();
  });
})();
