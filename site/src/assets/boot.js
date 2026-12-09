// Runs in <head> before the first paint (the site's security policy forbids inline scripts):
// marks the page as scripted, starts the hero's entrance and the moments' guards.
(function () {
  var html = document.documentElement;
  html.classList.add("js", "m-enter", "mo-js");
  setTimeout(function () { html.classList.add("m-enter-done"); }, 700);
  setTimeout(function () { html.classList.add("mo-safe"); }, 2500);
})();
