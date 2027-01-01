// Curseurs de profondeur (shared/depth.js), sur de faux éléments.

import assert from "node:assert/strict";
import { test } from "node:test";

import { depthSetting, showDepthSlider, shownDepth } from "../../static/js/shared/depth.js";

/** Comme un curseur : des textes, et la valeur bornée à ses limites. */
function slider(min = 0) {
  let value = min;
  const input = { min: String(min), max: "100", disabled: false };
  Object.defineProperty(input, "value", {
    get: () => String(value),
    set: (next) => {
      value = Math.min(Math.max(Number(next), Number(input.min)), Number(input.max));
    },
  });
  return input;
}

function show(options, min) {
  const input = slider(min);
  const output = {};
  showDepthSlider(input, output, { all: "tous", ...options });
  return [input.max, input.value, input.disabled, output.textContent];
}

test("sans réglage, le curseur est au bout de ce qui est connu", () => {
  assert.deepEqual(show({ setting: null, known: 12 }), [12, "12", false, "tous"]);
});

test("un réglage réduit est montré, et le bout de la course vaut « tout »", () => {
  const input = slider();
  showDepthSlider(input, {}, { setting: 3, known: 12, all: "tous" });
  assert.equal(depthSetting(input), 3);
  input.value = input.max;
  assert.equal(depthSetting(input), null);
});

test("un réglage au-delà de ce qui est connu montre tout", () => {
  assert.deepEqual(show({ setting: 20, known: 5 }), [5, "5", false, "tous"]);
  assert.equal(shownDepth(20, 5), 5);
  assert.equal(shownDepth(null, 5), 5);
  assert.equal(shownDepth(2, 5), 2);
});

test("rien à choisir : le curseur est désactivé", () => {
  assert.deepEqual(show({ setting: null, known: 0 }), [0, "0", true, "tous"]);
  // Le réseau commence à un degré.
  assert.deepEqual(show({ setting: null, known: 1 }, 1), [1, "1", true, "tous"]);
});
