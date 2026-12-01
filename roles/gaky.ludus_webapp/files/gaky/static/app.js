// DOM-based XSS: reads the URL fragment and writes it to the DOM via innerHTML.
// Trigger:  /#welcome=<img src=x onerror=alert(document.domain)>
(function () {
  var hash = decodeURIComponent(location.hash.slice(1));
  var m = hash.match(/welcome=(.*)/);
  if (m) {
    var el = document.getElementById("notice");
    if (el) { el.innerHTML = "Welcome, " + m[1]; }   // unsafe sink
  }
})();
