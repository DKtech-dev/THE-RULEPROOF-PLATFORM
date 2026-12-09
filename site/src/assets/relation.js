// The two sets of matched events, drawn for a verdict. Same geometry as site/render.py, which
// draws the static versions; the markup here is fixed text, never built from rule content.
"use strict";
(function () {
  const HEAD = '<svg class="relation" viewBox="0 0 340 196" role="img" aria-label="LABEL">' +
    '<rect class="space" x="1" y="1" width="338" height="194" rx="10"/><text class="space-label" x="12" y="20">all events</text>';
  const BODY = {
    NARROWED: '<ellipse class="set-old" cx="176" cy="108" rx="148" ry="76"/><ellipse class="set-new" cx="216" cy="112" rx="86" ry="48"/>' +
      '<text class="set-label" x="66" y="92">old</text><text class="set-label new" x="216" y="96" text-anchor="middle">new</text>' +
      '<text class="rel" x="216" y="122" text-anchor="middle">new ⊂ old</text><circle class="pt-lost" cx="86" cy="120" r="7"/>' +
      '<text class="pt-label" x="86" y="146" text-anchor="middle">lost event</text>',
    BROADENED: '<ellipse class="set-new" cx="176" cy="108" rx="148" ry="76"/><ellipse class="set-old" cx="216" cy="112" rx="86" ry="48"/>' +
      '<text class="set-label new" x="66" y="92">new</text><text class="set-label" x="216" y="96" text-anchor="middle">old</text>' +
      '<text class="rel" x="216" y="122" text-anchor="middle">old ⊂ new</text><circle class="pt-gain" cx="86" cy="120" r="7"/>' +
      '<text class="pt-label" x="86" y="146" text-anchor="middle">new match</text>',
    EQUIVALENT: '<ellipse class="set-old" cx="170" cy="108" rx="132" ry="70"/><ellipse class="set-same" cx="170" cy="108" rx="132" ry="70"/>' +
      '<text class="set-label" x="170" y="92" text-anchor="middle">old</text><text class="rel" x="170" y="116" text-anchor="middle">old = new</text>' +
      '<text class="set-label new" x="170" y="140" text-anchor="middle">new</text>',
    CHANGED: '<ellipse class="set-old" cx="128" cy="108" rx="104" ry="66"/><ellipse class="set-new" cx="212" cy="108" rx="104" ry="66"/>' +
      '<text class="set-label" x="74" y="66">old</text><text class="set-label new" x="266" y="66" text-anchor="end">new</text>' +
      '<circle class="pt-lost" cx="66" cy="112" r="7"/><text class="pt-label" x="66" y="138" text-anchor="middle">lost</text>' +
      '<circle class="pt-gain" cx="274" cy="112" r="7"/><text class="pt-label" x="274" y="138" text-anchor="middle">gained</text>',
    UNDETERMINED: '<ellipse class="set-same" cx="128" cy="108" rx="104" ry="66"/><ellipse class="set-same" cx="212" cy="108" rx="104" ry="66"/>' +
      '<text class="rel" x="170" y="114" text-anchor="middle">not decided</text>',
    FIRES: '<ellipse class="set-new" cx="170" cy="108" rx="120" ry="64"/><text class="set-label new" x="170" y="92" text-anchor="middle">rule</text>' +
      '<circle class="pt-gain" cx="170" cy="118" r="7"/><text class="pt-label" x="170" y="144" text-anchor="middle">an event that fires it</text>',
    NEVER: '<text class="rel" x="170" y="104" text-anchor="middle">rule = ∅</text>' +
      '<text class="pt-label" x="170" y="128" text-anchor="middle">no event satisfies the condition</text>',
  };
  const names = { NARROWED: "narrowed", BROADENED: "broadened", EQUIVALENT: "equivalent", CHANGED: "changed",
                  UNDETERMINED: "not decided", FIRES: "the rule can fire", NEVER: "the rule never fires" };
  window.RuleProofRelation = {
    markup(kind) {
      const k = BODY[kind] ? kind : "UNDETERMINED";
      return HEAD.replace("LABEL", "Events matched, " + names[k]) + BODY[k] + "</svg>";
    },
  };
})();
