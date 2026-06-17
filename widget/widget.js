(function () {
  "use strict";

  var script = document.currentScript || document.querySelector('script[data-api]');
  var apiUrl = script ? script.getAttribute('data-api') : "http://localhost:5000";

  if (!apiUrl) {
    console.error("SalesAgentWidget: data-api attribute is required on the script tag");
    return;
  }

  window.SalesAgentWidget = {
    verify: function (key) {
      return fetch(apiUrl + "/verify-key", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ key: key }),
      })
        .then(function (res) { return res.json(); })
        .catch(function (err) {
          return { valid: false, error: err.message };
        });
    },
  };
})();