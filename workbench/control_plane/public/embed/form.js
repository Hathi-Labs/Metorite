(function () {
  var d = document, w = window, T = /^[A-Za-z0-9_-]{8,64}$/;
  var s = d.currentScript;
  if (!s) {
    var all = d.getElementsByTagName("script");
    for (var i = all.length - 1; i >= 0; i--) {
      if (all[i].getAttribute("data-form") && !all[i].getAttribute("data-form-frame")) { s = all[i]; break; }
    }
  }
  if (!s) return;
  var token = s.getAttribute("data-form");
  if (!token || !T.test(token)) return;
  s.setAttribute("data-form-frame", "1");
  var all2 = d.getElementsByTagName("iframe");
  for (var j = 0; j < all2.length; j++) {
    if (all2[j].getAttribute("data-form-frame") === token) return;
  }
  var a = d.createElement("a");
  var u = s.src;
  if (typeof u !== "string" || !/^https?:\/\/[^\/?#]/i.test(u)) return;
  a.href = u;
  if (!a.host || !/^https?:$/.test(a.protocol)) return;
  var origin = a.protocol + "//" + a.host;
  var pp = s.getAttribute("data-page-path");
  if (!pp || !/^\/[A-Za-z0-9_\/-]{0,40}$/.test(pp)) pp = "/f";
  var q = [], uq = [];
  function pair(k, v) {
    if (!v) return "";
    try {
      v = String(v).slice(0, 500);
      if (/[\uD800-\uDBFF]$/.test(v)) v = v.slice(0, -1);
      return k + "=" + encodeURIComponent(v);
    } catch (err) { return err ? "" : ""; }
  }
  function add(k, v) { if ((v = pair(k, v))) q.push(v); }
  var l = w.location, keys = ["utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content"];
  var sp = new URLSearchParams(l.search || "");
  for (var n = 0; n < keys.length; n++) {
    var pv = pair(keys[n], sp.get(keys[n]));
    if (pv) { q.push(pv); uq.push(pv); }
  }
  var r = d.createElement("a"), ref = "";
  try {
    if (d.referrer) {
      r.href = d.referrer;
      if (/^https?:$/.test(r.protocol) && r.host) ref = r.protocol + "//" + r.host + r.pathname;
    }
  } catch (err) { ref = err ? "" : ""; }
  add("page_url", l.origin + l.pathname + (uq.length ? "?" + uq.join("&") : ""));
  add("referrer", ref);
  add("origin", l.origin);
  var tag = s.getAttribute("data-tag");
  if (tag && /^[a-z0-9][a-z0-9_-]{0,39}$/.test(tag)) add("tag", tag);
  q.push("embed=1");
  var f = d.createElement("iframe");
  f.src = origin + pp + "/" + token + "?" + q.join("&");
  f.setAttribute("data-form-frame", token);
  f.setAttribute("loading", "lazy");
  f.setAttribute("title", s.getAttribute("data-title") || "Form");
  f.style.cssText = "width:100%;border:0;display:block;height:420px";
  s.parentNode.insertBefore(f, s.nextSibling);
  w.addEventListener("message", function (e) {
    var m = e.data;
    if (e.origin !== origin || e.source !== f.contentWindow) return;
    if (!m || typeof m !== "object" || m.token !== token) return;
    if (m.type === "form:resize") {
      var h = m.height;
      if (typeof h !== "number" || !isFinite(h)) return;
      f.style.height = Math.min(6000, Math.max(120, h)) + "px";
    } else if (m.type === "form:done") {
      var ev = new CustomEvent("form:done", { detail: { token: token } });
      w.dispatchEvent(ev);
    }
  });
})();
