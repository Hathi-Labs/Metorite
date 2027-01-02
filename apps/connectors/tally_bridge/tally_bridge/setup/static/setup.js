// The setup page of the connector (TLY-6): one card for each step.
//
//   welcome -> domain -> companies -> code -> (the admin approves) -> confirm -> done
//
// With link mode off (address mode), the steps are welcome -> domain (TallyPrime
// only) -> companies -> address (the token) -> done.
//
// BC-OP-4b adds the kind step after welcome, while Business Central is on or no
// kind is chosen. For Business Central, the server step (Test connection)
// comes next, then the domain (link mode only), then the companies of the test.
// The key goes to the connector once, and the page never shows it again.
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

  var BC = "business-central";
  var CODE_LIFE_S = 600;
  var DOMAIN = /^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$/i;

  var view = "welcome";
  var last = null;          // the last /setup/api/state answer
  var linkTimer = null;     // polls the link block while the code waits
  var clockTimer = null;    // the countdown of the code
  var chosenKind = null;    // the kind that the customer chose on this page
  var lastTest = null;      // the last good answer of Test connection
  var pendingPin = null;    // the fingerprint that the last test showed
  var ended = false;        // CONN-7h: the key ended, so every call is refused

  // CONN-7h: a key from the connector icon lives 15 minutes. After that the
  // guard answers 403 "refused" to each call, and the page says so once.
  var ENDED = "This page has ended. Click the connector icon to open it again.";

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
      return r.json().then(function (data) {
        if (r.status === 403 && data && data.error === "refused") { return endPage(); }
        return { ok: r.ok, data: data };
      });
    });
  }

  // The key ended (or never worked). Stop each timer, and show one sentence
  // in the banner and in the line of the step that asked.
  function endPage() {
    ended = true;
    stopLinkTimer();
    stopClock();
    banner(ENDED);
    return { ok: false, ended: true, data: { error: ENDED } };
  }

  function linkOn() { return !!(last && last.link && last.link.mode !== "off"); }
  function mode() { return last && last.link ? last.link.mode : "off"; }

  // --- The kind (BC-OP-4b) -------------------------------------------------------

  function kindNow() { return chosenKind || (last && last.kind ? last.kind.saved : "tally"); }
  function isBc() { return kindNow() === BC; }
  function kindShown() { return !!(last && last.kind && last.kind.show); }
  function labelOf(kind) {
    var found = (last && last.kind ? last.kind.offered : []).filter(function (k) { return k.kind === kind; });
    return found.length ? found[0].label : (kind === BC ? "Business Central (on-premises)" : "TallyPrime");
  }

  // The cards of the customer's choices, in order, for the kind of this page.
  function steps() {
    var out = ["welcome"];
    if (kindShown()) { out.push("kind"); }
    if (isBc()) {
      out.push("bc");
      if (linkOn()) { out.push("domain"); }
    } else {
      out.push("domain");
    }
    return out.concat(["companies", "code", "confirm"]);
  }
  function after(card) { var o = steps(); return o[o.indexOf(card) + 1] || card; }
  function before(card) { var o = steps(); return o[o.indexOf(card) - 1] || "welcome"; }

  // --- The banner over the card -------------------------------------------------

  function banner(message, good) {
    var b = $("link-line");
    if (ended) { message = ENDED; good = false; }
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
    var order = steps();
    var at = order.indexOf(next);
    if (next === "address") { at = order.indexOf("code"); }
    if (next === "done") { at = order.length; }
    Array.prototype.forEach.call(document.querySelectorAll(".steps li"), function (li) {
      var i = order.indexOf(li.getAttribute("data-step"));
      li.hidden = i < 0;
      li.classList.toggle("done", i >= 0 && i < at);
      li.classList.toggle("now", i >= 0 && i === at);
    });
    // CONN-7h: an ended page starts no clock again.
    if (next === "code" && !ended) { startClock(); } else { stopClock(); }
    if (next === "domain") { window.setTimeout(function () { if (linkOn()) { $("link-domain").focus(); } }, 0); }
    if (next === "bc") { window.setTimeout(function () { $("bc-server").focus(); }, 0); }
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
    $("tally-find").hidden = isBc();
    var line = $("tally-line");
    line.classList.remove("ok", "bad");
    if (s.tally.up) {
      var n = s.tally.companies.length;
      line.textContent = n ? "TallyPrime found on this computer"
        : "TallyPrime is open, but no company is open in it. Open one in TallyPrime.";
      line.classList.add(n ? "ok" : "bad");
      $("tally-help").hidden = true;
    } else {
      line.textContent = "TallyPrime is not running, or its server is off.";
      line.classList.add("bad");
      $("tally-help").hidden = false;
    }
    $("link-pair").hidden = !linkOn();
    $("tally-title").hidden = linkOn() || isBc();
    checkDomainStep();
  }

  function checkDomainStep() {
    var up = isBc() || !!(last && last.tally.up && last.tally.companies.length);
    var domainOk = !linkOn() || DOMAIN.test($("link-domain").value.trim());
    $("domain-next").disabled = !(up && domainOk);
  }

  // --- Step 3: the companies -----------------------------------------------------

  function paintCompanies(s) {
    var box = $("companies");
    box.textContent = "";
    var bc = isBc();
    var open = bc
      ? (lastTest ? lastTest.companies.map(function (c) { return c.name; }) : null)
      : (s.tally.up ? s.tally.companies : null);
    if (!open || open.length === 0) {
      var p = document.createElement("p");
      p.className = "empty";
      if (bc) {
        p.textContent = open ? "Business Central has no company for this user." : "Press Test connection first.";
      } else {
        p.textContent = open ? "No company is open in TallyPrime. Open one in TallyPrime. Then press Back and Continue." : "Find TallyPrime first.";
      }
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
      // Business Central: the page picks none by default (§3.8.15.6 step 5).
      tick.checked = s.allowed.indexOf(name) >= 0 || (!bc && open.length === 1 && s.allowed.length === 0);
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
    var running = last && last.kind ? last.kind.running : "tally";
    var up = running === "tally" ? s.tally.up : !!s.source_up;
    text("fact-source", labelOf(running));
    text("fact-tally", up ? "Running" : (running === "tally" ? "Closed" : "Does not answer"));
    $("fact-tally").classList.toggle("bad", !up);
    text("fact-companies", s.allowed.length ? s.allowed.join(", ") : "None");
    text("fact-last", s.last_call ? new Date(s.last_call).toLocaleString() : "None yet");
    text("done-line",
      labelOf(running) + " is " + (up ? "up" : "down") + ". Allowed companies: " +
      (s.allowed.length ? s.allowed.join(", ") : "none") + ".");
    $("link-unlink").hidden = !linked;
  }

  // TLY-2d: the machine switches show only with link mode (the state holds "machine" then).
  function showMachine(m) {
    $("machine").hidden = !m;
    if (!m) { return; }
    // LCJ-2b: both switches start ON until a person saves. The connector says
    // so with "saved". A saved choice, even OFF and OFF, always wins.
    var chosen = !!m.saved;
    $("machine-start").checked = chosen ? !!m.start_tally_at_signin : true;
    $("machine-exe").textContent = m.tally_exe || "not found yet. Ask your administrator for help.";
    $("machine-awake").checked = chosen ? !!m.keep_awake : true;
    if (m.problem) { $("machine-line").textContent = m.problem; }
  }

  // --- The kind step (BC-OP-4b) ----------------------------------------------------

  function chosenRadio() {
    var on = document.querySelector("#kinds input:checked");
    return on ? on.value : null;
  }

  function paintKinds(s) {
    var box = $("kinds");
    var keep = chosenRadio() || chosenKind || (s.kind ? s.kind.saved : "");
    box.textContent = "";
    var offered = s.kind ? s.kind.offered : [];
    if (!offered.length) {
      var p = document.createElement("p");
      p.className = "empty";
      p.textContent = "This computer offers no connector kind in this release.";
      box.appendChild(p);
    }
    offered.forEach(function (k) {
      var label = document.createElement("label");
      label.className = "choice";
      var radio = document.createElement("input");
      radio.type = "radio";
      radio.name = "kind";
      radio.value = k.kind;
      radio.checked = k.kind === keep;
      radio.addEventListener("change", function () { $("kind-next").disabled = false; });
      var span = document.createElement("span");
      span.textContent = k.label;
      label.appendChild(radio);
      label.appendChild(span);
      box.appendChild(label);
    });
    $("kind-next").disabled = !chosenRadio();
  }

  // --- The Business Central step (BC-OP-4b) ----------------------------------------

  // Fill the fields from the saved settings. The key is never in the state.
  function paintBc(s) {
    var b = s && s.bc;
    if (!b) { return; }
    $("bc-server").value = b.server || "";
    $("bc-port").value = String(b.port || 7048);
    $("bc-instance").value = b.instance || "";
    $("bc-tls").querySelector("option[value=pin]").hidden = !b.pinned;
    $("bc-tls").value = b.tls === "pin" && !b.pinned ? "verify" : (b.tls || "verify");
    $("bc-auth").value = b.auth || "basic";
    $("bc-user").value = b.user || "";
    $("bc-secret").value = "";
    $("bc-saved").hidden = !b.key_saved;
    $("bc-saved").textContent = b.key_saved
      ? "A key is saved for " + b.user + ". Leave the key empty to keep it."
      : "";
    paintBcNotes();
  }

  function paintBcNotes() {
    var windows = $("bc-auth").value === "windows";
    text("bc-user-label", windows ? "Domain user (DOMAIN\\user)" : "User name");
    text("bc-secret-label", windows ? "Password" : "Web service access key");
    $("bc-plain-note").hidden = $("bc-tls").value !== "plain";
    // BC-OP-BJ1: 7048 is an assumption until the customer confirms the port.
    var port = $("bc-port").value.trim();
    $("bc-port-note").hidden = port !== "" && port !== "7048";
  }

  function bcBody() {
    return {
      server: $("bc-server").value.trim(),
      port: $("bc-port").value.trim(),
      instance: $("bc-instance").value.trim(),
      tls: $("bc-tls").value,
      auth: $("bc-auth").value,
      user: $("bc-user").value.trim(),
      secret: $("bc-secret").value
    };
  }

  function paintTest(t) {
    $("bc-result").hidden = false;
    text("bc-mode", t.mode_label || t.mode);
    text("bc-version", t.version || "Not known");
    text("bc-count", String(t.companies.length) + (t.more ? " or more" : ""));
    var box = $("bc-pages");
    box.textContent = "";
    var missing = t.pages.filter(function (p) { return p.published !== true; });
    missing.forEach(function (p) {
      var line = document.createElement("p");
      line.textContent = p.published === false
        ? "The page " + p.page + " (" + p.service + ") is not published as a web service. Its admin publishes it."
        : "The page " + p.page + " (" + p.service + ") could not be checked now.";
      box.appendChild(line);
    });
    box.hidden = missing.length === 0;
  }

  // Save the server and the sign-in, then test them. The key leaves the field
  // after the save, so the page holds it for no longer than it must.
  function testBc() {
    var button = $("bc-test");
    busy(button, true);
    text("bc-line", "");
    $("bc-pin").hidden = true;
    $("bc-result").hidden = true;
    $("bc-next").disabled = true;
    lastTest = null;
    return call("POST", "/setup/api/bc/server", bcBody()).then(function (saved) {
      if (!saved.ok) {
        busy(button, false);
        text("bc-line", saved.data.error || "The server was not saved.");
        return;
      }
      $("bc-secret").value = "";
      return call("POST", "/setup/api/bc/test", {}).then(function (res) {
        busy(button, false);
        if (!res.ok) {
          text("bc-line", res.data.error || "The test failed.");
          if (res.data.fingerprint) {
            pendingPin = res.data.fingerprint;
            text("bc-fingerprint", res.data.fingerprint.replace(/(..)(?!$)/g, "$1:"));
            $("bc-pin").hidden = false;
          }
          return load();
        }
        lastTest = res.data;
        paintTest(res.data);
        $("bc-next").disabled = res.data.companies.length === 0;
        return load().then(function () { paintBc(last); });
      });
    }, function () {
      busy(button, false);
      text("bc-line", "The connector did not answer. Try again.");
    });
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

      text("welcome-source", labelOf(kindNow()));
      paintKinds(s);
      paintTally(s);
      if (!keepTicks) { paintCompanies(s); }
      text("link-code", s.link.code || "");
      text("link-host", s.link.host || "");
      $("link-host-line").hidden = !s.link.host;
      $("link-host-warning").hidden = !s.link.other_host;
      text("link-company", s.link.company || "");
      checkConfirm();
      showMachine(s.machine);
      text("address", s.address || "not set (set PUBLIC_HOST to the tunnel host name)");
      text("token-line", s.token_set
        ? "An access token exists. Make a new one only to replace it."
        : "No access token yet.");
      text("version", "Version " + s.bridge_version);
      paintDone(s);

      if (s.kind && s.kind.restart && s.kind.saved) {
        banner("Restart the connector to use " + labelOf(s.kind.saved) + ". Then connect it.");
      } else if (s.link.error) {
        banner(s.link.error);
      } else if (m === "disconnected") {
        banner("Your admin disconnected this computer. Connect it again to go on.");
      } else if (m === "waiting_confirm") {
        banner("");
      }

      // The admin ended the link: the welcome card offers a new pairing.
      var again = m === "disconnected";
      $("welcome-lead").hidden = again;
      $("welcome-ended").hidden = !again;
      $("welcome-start").hidden = again;
      $("welcome-again").hidden = !again;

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
        // True when nothing is left to say, so no caller hides the message.
        return !message;
      });
    }, function () {
      banner("The connector did not answer. Try again.");
      return false;
    });
  }

  function busy(button, on) { button.disabled = on; button.setAttribute("aria-busy", on ? "true" : "false"); }

  // --- Wiring -------------------------------------------------------------------

  Array.prototype.forEach.call(document.querySelectorAll("[data-back]"), function (b) {
    b.addEventListener("click", function () { banner(""); show(before(view)); });
  });

  function startFromWelcome() {
    banner("");
    if (isBc()) { paintBc(last); }
    show(after("welcome"));
    load();
  }
  $("welcome-start").addEventListener("click", startFromWelcome);
  $("welcome-again").addEventListener("click", startFromWelcome);

  $("kind-next").addEventListener("click", function () {
    var picked = chosenRadio();
    if (!picked) { return; }
    var button = $("kind-next");
    text("kind-line", "");
    chosenKind = picked;
    if (picked === BC) {
      // The server step saves the kind with the server (it needs both).
      paintBc(last);
      show(after("kind"));
      return;
    }
    if (last && last.kind && last.kind.saved === picked) { show(after("kind")); return; }
    busy(button, true);
    call("POST", "/setup/api/kind", { kind: picked }).then(function (res) {
      busy(button, false);
      if (!res.ok) { text("kind-line", res.data.error || "The kind was not saved."); return; }
      return load().then(function () { show(after("kind")); });
    }, function () {
      busy(button, false);
      text("kind-line", "The connector did not answer. Try again.");
    });
  });

  $("bc-tls").addEventListener("change", paintBcNotes);
  $("bc-auth").addEventListener("change", paintBcNotes);
  $("bc-port").addEventListener("input", paintBcNotes);
  $("bc-test").addEventListener("click", testBc);
  $("bc-pin-yes").addEventListener("click", function () {
    if (!pendingPin) { return; }
    var button = $("bc-pin-yes");
    busy(button, true);
    call("POST", "/setup/api/bc/pin", { sha256: pendingPin }).then(function (res) {
      busy(button, false);
      if (!res.ok) { text("bc-line", res.data.error || "The certificate was not saved."); return; }
      $("bc-tls").querySelector("option[value=pin]").hidden = false;
      $("bc-tls").value = "pin";
      return testBc();
    }, function () {
      busy(button, false);
      text("bc-line", "The connector did not answer. Try again.");
    });
  });
  $("bc-next").addEventListener("click", function () {
    banner("");
    paintCompanies(last);
    show(after("bc"));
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
    show(after("domain"));
  });

  $("save-companies").addEventListener("click", function () {
    var button = $("save-companies");
    busy(button, true);
    text("companies-line", "");
    var route = isBc() ? "/setup/api/bc/companies" : "/setup/api/companies";
    call("POST", route, { companies: chosen() }).then(function (res) {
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
    linkCall("/setup/api/link/confirm", { company: $("link-confirm-name").value }).then(function () {
      checkConfirm();
    });
  });
  $("link-refuse").addEventListener("click", function () {
    linkCall("/setup/api/link/unlink", {}).then(function (clean) {
      if (clean) { banner("Refused. Nothing from your books was shared. Check the domain, then start again."); }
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

  // LCJ-7a: one plain text block for a support call. It copies at once, or
  // shows the text selected, so the person can copy it by hand.
  $("copy-diagnostics").addEventListener("click", function () {
    var button = $("copy-diagnostics");
    busy(button, true);
    var init = { method: "GET", headers: { "X-Setup-Key": key }, cache: "no-store" };
    fetch("/setup/api/diagnostics", init).then(function (r) {
      if (r.status === 403) { endPage(); return null; }
      return r.ok ? r.text() : null;
    }).then(function (block) {
      if (block === null) { text("diagnostics-line", "The diagnostics could not be read."); return null; }
      var area = $("diagnostics-text");
      var fallback = function () {
        area.value = block;
        area.hidden = false;
        if (area.select) { area.select(); }
        text("diagnostics-line", "Copy the text below.");
      };
      var clip = window.navigator && window.navigator.clipboard;
      if (!clip || !clip.writeText) { fallback(); return null; }
      return clip.writeText(block).then(function () {
        area.hidden = true;
        text("diagnostics-line", "Copied.");
      }, fallback);
    }).catch(function () {
      text("diagnostics-line", "The diagnostics could not be read.");
    }).then(function () { busy(button, false); });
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
