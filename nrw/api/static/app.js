// Operator UI helpers. Everything works without this file except the 5 s refresh and the
// connection-lost banner (doc/07 s3).
(function () {
  "use strict";

  // Role switch: submit on change (the <noscript> button covers no-JS browsers).
  document.addEventListener("change", function (e) {
    var el = e.target;
    if (el && el.hasAttribute && el.hasAttribute("data-autosubmit") && el.form) {
      el.form.submit();
    }
  });

  // "Connection lost" after two refreshes in a row fail for the same polled element.
  var failures = {};
  function banner(show) {
    var el = document.getElementById("conn-lost");
    if (!el) return;
    if (show) {
      var status = document.getElementById("status");
      var when = status ? status.getAttribute("data-snapshot") : "the last snapshot";
      var slot = el.querySelector("[data-snapshot-time]");
      if (slot) slot.textContent = when || "the last snapshot";
    }
    el.hidden = !show;
  }
  document.addEventListener("htmx:afterRequest", function (e) {
    var elt = e.detail && e.detail.elt;
    if (!elt || !elt.hasAttribute || !elt.hasAttribute("data-poll")) return;
    var key = elt.id || "poll";
    if (e.detail.successful) {
      failures[key] = 0;
      var any = Object.keys(failures).some(function (k) { return failures[k] >= 2; });
      if (!any) banner(false);
    } else {
      failures[key] = (failures[key] || 0) + 1;
      if (failures[key] >= 2) banner(true);
    }
  });
})();
