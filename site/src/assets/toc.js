// Marks the section being read in the page's table of contents: the last section whose top has
// passed a line 35% down the viewport, or the first one at the top of the page.
"use strict";
(function () {
  const links = [...document.querySelectorAll(".toc a")];
  if (!links.length) return;
  const sections = links.map((a) => document.getElementById(a.getAttribute("href").slice(1))).filter(Boolean);
  let frame = 0;
  function update() {
    frame = 0;
    const line = innerHeight * 0.35;
    let current = 0;
    sections.forEach((s, i) => { if (s.getBoundingClientRect().top <= line) current = i; });
    if (innerHeight + scrollY >= document.documentElement.scrollHeight - 2) current = sections.length - 1;
    links.forEach((a, i) => {
      a.classList.toggle("is-current", i === current);
      if (i === current) a.setAttribute("aria-current", "location"); else a.removeAttribute("aria-current");
    });
  }
  addEventListener("scroll", () => { if (!frame) frame = requestAnimationFrame(update); }, { passive: true });
  addEventListener("resize", update);
  update();
})();
