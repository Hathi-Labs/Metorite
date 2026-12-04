// The setup page of the Tally connector (TLY-6): one card for each step.
//
//   welcome -> domain -> companies -> code -> (the admin approves) -> confirm -> done
//
// With link mode off (address mode), the steps are welcome -> domain (TallyPrime
// only) -> companies -> address (the token) -> done.
//
// The page reads the per-install key once from the address, takes it out of the
// address bar, and sends it on each call in X-Setup-Key. Every value goes into
// the page with textContent, never as HTML. The bridge owns the state: the page
// only picks the card that matches it. The pairing starts only when the
// customer leaves step 3, so the 10 minutes of the code start at step 4.
"use strict";
(function () {
  var key = new URLSearchParams(window.location.search).get("k") || "";
  window.history.replaceState(null, "", "/setup");

  var ORDER = ["welcome", "domain", "companies", "code", "confirm"];
  var CODE_LIFE_S = 600;
  var DOMAIN = /^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$/i;

  var view = "welcome";
  var last = null;          // the last /setup/api/state answer
  var linkTimer = null;     // polls the link block while the code waits
  var clockTimer = null;    // the countdown of the code

  function $(id) { return document.getElementById(id); }
  function text(id, value) { $(id).textContent = value; }

  function remember(name, value) {
    try { window.sessionStorage.setItem(name, value); } catch (e) { /* private mode */ }
  }
  function recall(name) {
    try { return window.sessionStorage.getItem(name); } catch (e) { return null; }
  }

  function call(method, path, body) {
    var init = { method: method, headers: { "X-Setup-Key": key }, cache: "no-store" };
    if (body !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(body);
    }
    return fetch(path, init).then(function (r) {
      return r.json().then(function (data) { return { ok: r.ok, data: data }; });
    });
  }

  function linkOn() { return !!(last && last.link && last.link.mode !== "off"); }
  function mode() { return last && last.link ? last.link.mode : "off"; }

  // --- The banner over the card -------------------------------------------------

  function banner(message, good) {
    var b = $("link-line");
    b.textContent = message || "";
    b.hidden = !message;
    b.classList.toggle("good", !!good);
  }

  // --- Which card shows ----------------------------------------------------------

  function show(next) {
    view = next;
    Array.prototype.forEach.call(document.querySelectorAll(".view"), function (v) {
      v.hidden = v.id !== "view-" + next;
    });
    var at = ORDER.indexOf(next);
    if (next === "address") { at = 3; }
    if (next === "done") { at = ORDER.length; }
    Array.prototype.forEach.call(document.querySelectorAll(".steps li"), function (li, i) {
      li.classList.toggle("done", i < at);
      li.classList.toggle("now", i === at);
    });
    if (next === "code") { startClock(); } else { stopClock(); }
    if (next === "domain") { window.setTimeout(function () { if (linkOn()) { $("link-domain").focus(); } }, 0); }
    if (next === "confirm") { window.setTimeout(function () { $("link-confirm-name").focus(); }, 0); }
  }

  // The bridge state decides the card when it is past the customer's choices.
  function cardFor(s) {
    var m = s.link ? s.link.mode : "off";
    if (m === "waiting_approval") { return "code"; }
    if (m === "waiting_confirm") { return "confirm"; }
    if (m === "linked") { return view === "companies" ? "companies" : "done"; }
    if (["code", "confirm"].indexOf(view) >= 0) { return "welcome"; }
    if (m === "off" && view === "welcome" && s.token_set && s.allowed.length) { return "done"; }
    if (view === "done" && m !== "off") { return "welcome"; }
    return view;
  }

  // --- Step 2: the domain and TallyPrime -----------------------------------------

  function paintTally(s) {
    var line = $("tally-line");
    line.classList.remove("ok", "bad");
    if (s.tally.up) {
      var n = s.tally.companies.length;
      line.textContent = "TallyPrime found on this computer" +
        (n ? "" : ", but no company is open");
      line.classList.add(n ? "ok" : "bad");
      $("tally-help").hidden = true;
    } else {
      line.textContent = "TallyPrime is not running, or its server is off.";
      line.classList.add("bad");
      $("tally-help").hidden = false;
    }
    $("link-pair").hidden = !linkOn();
    $("tally-title").hidden = linkOn();
    checkDomainStep();
  }

  function checkDomainStep() {
    var up = !!(last && last.tally.up && last.tally.companies.length);
    var domainOk = !linkOn() || DOMAIN.test($("link-domain").value.trim());
    $("domain-next").disabled = !(up && domainOk);
  }

  // --- Step 3: the companies -----------------------------------------------------

  function paintCompanies(s) {
    var box = $("companies");
    box.textContent = "";
    var open = s.tally.up ? s.tally.companies : null;
    if (!open || open.length === 0) {
      var p = document.createElement("p");
      p.className = "empty";
      p.textContent = open ? "TallyPrime has no company open. Open one, then go back." : "Find TallyPrime first.";
      box.appendChild(p);
      checkCompanies();
      return;
    }
    open.forEach(function (name) {
      var label = document.createElement("label");
      label.className = "choice";
      var tick = document.createElement("input");
      tick.type = "checkbox";
      tick.value = name;
      tick.checked = s.allowed.indexOf(name) >= 0 || (open.length === 1 && s.allowed.length === 0);
      tick.addEventListener("change", checkCompanies);
      var span = document.createElement("span");
      span.textContent = name;
      label.appendChild(tick);
      label.appendChild(span);
      box.appendChild(label);
    });
    checkCompanies();
  }

  function chosen() {
    return Array.prototype.filter.call(
      document.querySelectorAll("#companies input"), function (i) { return i.checked; }
    ).map(function (i) { return i.value; });
  }

  function checkCompanies() {
    $("save-companies").disabled = chosen().length === 0;
  }

  // --- Step 4: the code and its clock --------------------------------------------

  function startClock() {
    stopClock();
    tick();
    clockTimer = window.setInterval(tick, 1000);
  }
  function stopClock() {
    if (clockTimer !== null) { window.clearInterval(clockTimer); clockTimer = null; }
  }
  function tick() {
    var code = $("link-code").textContent;
    if (!code) { return; }
    var since = parseInt(recall("code-at:" + code) || "", 10);
    if (!since) { since = Date.now(); remember("code-at:" + code, String(since)); }
    var left = CODE_LIFE_S - Math.floor((Date.now() - since) / 1000);
    if (left <= 0) {
      text("link-ends", "The code has ended. Cancel, then start again.");
      return;
    }
    var m = Math.floor(left / 60), sec = left % 60;
    text("link-ends", "Works once. Ends in " + m + ":" + (sec < 10 ? "0" : "") + sec + ".");
  }

  function stopLinkTimer() {
    if (linkTimer !== null) { window.clearInterval(linkTimer); linkTimer = null; }
  }

  // While it waits for the approval, the page reads the link block only. It
  // does not rebuild the company ticks, and it does not ask TallyPrime.
  function loadLink() {
    return call("GET", "/setup/api/link/state").then(function (res) {
      if (!res.ok) { stopLinkTimer(); return; }
      var before = mode();
      last.link = res.data.link;
      if (res.data.link.mode !== before) { stopLinkTimer(); load(); }
    }, stopLinkTimer);
  }

  // --- Step 6: confirm the company -----------------------------------------------

  function checkConfirm() {
    var want = (last && last.link && last.link.company) || "";
    $("link-confirm").disabled = !want || $("link-confirm-name").value.trim() !== want;
  }

  // --- Done -----------------------------------------------------------------------

  function paintDone(s) {
    var m = mode();
    var linked = m === "linked";
    text("done-title", linked ? "Connected" : "All set");
    text("done-lead", linked
      ? "to " + (s.link.company || "")
      : (s.token_set ? "Your admin connects with the address and the token." : "Make an access token for your admin."));
    text("fact-tally", s.tally.up ? "Running" : "Closed");
    $("fact-tally").classList.toggle("bad", !s.tally.up);
    text("fact-companies", s.allowed.length ? s.allowed.join(", ") : "None");
    text("fact-last", s.last_call ? new Date(s.last_call).toLocaleString() : "None yet");
    text("done-line",
      "Tally is " + (s.tally.up ? "up" : "down") + ". Allowed companies: " +
      (s.allowed.length ? s.allowed.join(", ") : "none") + ".");
    $("link-unlink").hidden = !linked;
  }

  // TLY-2d: the machine switches show only with link mode (the state holds "machine" then).
  function showMachine(m) {
    $("machine").hidden = !m;
    if (!m) { return; }
    $("machine-start").checked = !!m.start_tally_at_signin;
    $("machine-exe").textContent = m.tally_exe || "not set";
    $("machine-awake").checked = !!m.keep_awake;
    if (m.problem) { $("machine-line").textContent = m.problem; }
  }

  // --- Load the state and paint ---------------------------------------------------

  function load() {
    return call("GET", "/setup/api/state").then(function (res) {
      if (!res.ok) {
        banner("This page has no access. Open it again from the connector.");
        stopLinkTimer();
        return;
      }
      var s = res.data;
      var keepTicks = view === "companies" && last !== null;
      last = s;
      var m = mode();

      paintTally(s);
      if (!keepTicks) { paintCompanies(s); }
      text("link-code", s.link.code || "");
      text("link-company", s.link.company || "");
      checkConfirm();
      showMachine(s.machine);
      text("address", s.address || "not set (set PUBLIC_HOST to the tunnel host name)");
      text("token-line", s.token_set
        ? "An access token exists. Make a new one only to replace it."
        : "No access token yet.");
      text("version", "Version " + s.bridge_version);
      paintDone(s);

      if (s.link.error) {
        banner(s.link.error);
      } else if (m === "disconnected") {
        banner("Your admin disconnected this computer. Connect it again to go on.");
      } else if (m === "waiting_confirm") {
        banner("");
      }

      show(cardFor(s));

      if (m === "waiting_approval" && linkTimer === null) {
        linkTimer = window.setInterval(loadLink, 3000);
      } else if (m !== "waiting_approval") {
        stopLinkTimer();
      }
    }, function () {
      banner("The connector did not answer. Check that it runs, then reload this page.");
    });
  }

  function linkCall(path, body) {
    return call("POST", path, body).then(function (res) {
      var message = (!res.ok || res.data.note) ? (res.data.error || res.data.note || "Refused.") : "";
      return load().then(function () {
        // load() paints the state; the answer of this call stays on top.
        if (message) { banner(message); }
        return res.ok;
      });
    }, function () {
      banner("The connector did not answer. Try again.");
      return false;
    });
  }

  function busy(button, on) { button.disabled = on; button.setAttribute("aria-busy", on ? "true" : "false"); }

  // --- Wiring -------------------------------------------------------------------

  Array.prototype.forEach.call(document.querySelectorAll("[data-back]"), function (b) {
    b.addEventListener("click", function () { banner(""); show(b.getAttribute("data-back")); });
  });

  $("welcome-start").addEventListener("click", function () {
    banner("");
    show("domain");
    load();
  });

  $("link-domain").value = recall("domain") || "";
  $("link-domain").addEventListener("input", function () {
    remember("domain", $("link-domain").value.trim());
    checkDomainStep();
  });
  $("link-domain").addEventListener("keydown", function (e) {
    if (e.key === "Enter" && !$("domain-next").disabled) { $("domain-next").click(); }
  });
  $("recheck").addEventListener("click", load);
  $("domain-next").addEventListener("click", function () {
    banner("");
    paintCompanies(last);
    show("companies");
  });

  $("save-companies").addEventListener("click", function () {
    var button = $("save-companies");
    busy(button, true);
    text("companies-line", "");
    call("POST", "/setup/api/companies", { companies: chosen() }).then(function (res) {
      if (!res.ok) {
        busy(button, false);
        text("companies-line", res.data.error || "The companies were not saved.");
        return;
      }
      if (!linkOn()) { busy(button, false); show("address"); return load(); }
      if (mode() === "linked") { busy(button, false); view = "done"; return load(); }
      // Step 4 starts here: the pairing and its 10 minutes.
      return linkCall("/setup/api/link/pair", { domain: $("link-domain").value.trim() })
        .then(function () { busy(button, false); });
    }, function () {
      busy(button, false);
      text("companies-line", "The connector did not answer. Try again.");
    });
  });

  $("link-cancel").addEventListener("click", function () {
    stopLinkTimer();
    linkCall("/setup/api/link/unlink", {}).then(function () { show("companies"); });
  });

  $("link-confirm-name").addEventListener("input", checkConfirm);
  $("link-confirm-name").addEventListener("keydown", function (e) {
    if (e.key === "Enter" && !$("link-confirm").disabled) { $("link-confirm").click(); }
  });
  $("link-confirm").addEventListener("click", function () {
    busy($("link-confirm"), true);
    linkCall("/setup/api/link/confirm", { company: $("link-confirm-name").value }).then(function (ok) {
      checkConfirm();
    });
  });
  $("link-refuse").addEventListener("click", function () {
    linkCall("/setup/api/link/unlink", {}).then(function () {
      banner("Refused. Nothing from your books was shared. Check the domain, then start again.");
      show("welcome");
    });
  });
  $("link-unlink").addEventListener("click", function () {
    linkCall("/setup/api/link/unlink", {}).then(function () { show("welcome"); });
  });

  $("done-companies").addEventListener("click", function () {
    paintCompanies(last);
    show("companies");
  });

  $("machine-save").addEventListener("click", function () {
    var button = $("machine-save");
    busy(button, true);
    call("POST", "/setup/api/machine", {
      start_tally_at_signin: $("machine-start").checked,
      keep_awake: $("machine-awake").checked
    }).then(function (res) {
      busy(button, false);
      if (!res.ok) {
        $("machine-line").textContent = res.data.error || "The switches were not saved.";
        return;
      }
      showMachine(res.data.machine);
      $("machine-line").textContent = res.data.note || "Saved.";
    }, function () {
      busy(button, false);
      $("machine-line").textContent = "The connector did not answer.";
    });
  });

  $("new-token").addEventListener("click", function () {
    call("POST", "/setup/api/token", {}).then(function (res) {
      if (!res.ok) { text("token-line", res.data.error || "No token was made."); return; }
      text("token", res.data.token);
      $("token-box").hidden = false;
      return load();
    });
  });
  $("address-done").addEventListener("click", function () { show("done"); });

  show("welcome");
  load();
})();
