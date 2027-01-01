// La géométrie de la vue d'ensemble : repères, passage à la vignette, cadre, place du bloc.

import assert from "node:assert/strict";
import test from "node:test";

import {
  boundsOf,
  capPadding,
  clearBottom,
  frameRect,
  marksTouch,
  overlaps,
  projection,
  stepAside,
} from "../../static/js/shared/minimap-geometry.js";

const SIZE = { width: 200, height: 100 };

test("le rectangle des repères, points compris ; null sans repère", () => {
  assert.equal(boundsOf([]), null);
  assert.deepEqual(boundsOf([{ x: -10, y: 5 }, { x: 0, y: 0, width: 30, height: 20 }]), {
    x: -10,
    y: 0,
    width: 40,
    height: 20,
  });
});

test("le dessin tient dans la vignette, centré, à la même échelle sur les deux axes", () => {
  const view = projection({ x: 100, y: 100, width: 1000, height: 100 }, SIZE, { margin: 0 });
  assert.equal(view.scaleX, view.scaleY);
  assert.deepEqual(view.toMap(100, 100), [0, 40]);
  assert.deepEqual(view.toMap(1100, 200), [200, 60]);
  assert.deepEqual(view.toWorld(100, 50), [600, 150]);
});

test("étiré, chaque axe remplit la vignette (frise : colonnes et années)", () => {
  const view = projection({ x: 0, y: 1800, width: 1000, height: 200 }, SIZE, { stretch: true, margin: 0 });
  assert.deepEqual(view.toMap(0, 1800), [0, 0]);
  assert.deepEqual(view.toMap(1000, 2000), [200, 100]);
});

test("un seul point : au milieu, sans échelle infinie", () => {
  const view = projection({ x: 7, y: 8, width: 0, height: 0 }, SIZE, { minSpan: 10, margin: 0 });
  assert.deepEqual(view.toMap(7, 8), [100, 50]);
  assert.equal(view.scaleX, 10);
});

const view = projection({ x: 0, y: 0, width: 200, height: 100 }, SIZE, { margin: 0 });

test("le cadre montre la partie visible", () => {
  assert.deepEqual(frameRect(view, { x: 50, y: 25, width: 100, height: 50 }, SIZE), {
    x: 50,
    y: 25,
    width: 100,
    height: 50,
  });
});

test("le cadre reste entier, à distance des bords, même loin du dessin", () => {
  assert.deepEqual(frameRect(view, { x: -100, y: -100, width: 500, height: 500 }, SIZE), {
    x: 3,
    y: 3,
    width: 194,
    height: 94,
  });
  assert.deepEqual(frameRect(view, { x: 900, y: -900, width: 50, height: 50 }, SIZE), {
    x: 191,
    y: 3,
    width: 6,
    height: 6,
  });
});

test("recouvrement : des bords qui se touchent ne comptent pas", () => {
  const box = { x: 0, y: 0, width: 10, height: 10 };
  assert.ok(overlaps(box, { x: 5, y: 5, width: 10, height: 10 }));
  assert.ok(!overlaps(box, { x: 10, y: 0, width: 10, height: 10 }));
  assert.ok(marksTouch([{ x: 1, y: 1, width: 2, height: 2 }], { x: 100, y: 100, k: 10 }, { x: 105, y: 105, width: 20, height: 20 }));
  assert.ok(!marksTouch([{ x: 1, y: 1 }], { x: 0, y: 0, k: 1 }, { x: 5, y: 5, width: 5, height: 5 }));
});

const AREA = { width: 1000, height: 600 };
const DOCK = { x: 12, width: 250, height: 200 };

test("en bas quand la place est libre, ou que l'obstacle est à côté", () => {
  const panel = { x: 680, y: 10, width: 300, height: 580 };
  assert.equal(clearBottom(AREA, DOCK, [panel], 10), 10);
});

test("au-dessus d'une feuille en bas d'écran", () => {
  assert.equal(clearBottom(AREA, DOCK, [{ x: 0, y: 320, width: 1000, height: 280 }], 10), 290);
});

test("au-dessus de l'attribution puis de ce qui est encore dessus", () => {
  const obstacles = [
    { x: 200, y: 360, width: 200, height: 40 },
    { x: 180, y: 584, width: 230, height: 16 },
  ];
  assert.equal(clearBottom(AREA, DOCK, obstacles, 10), 250);
});

test("sans place au-dessus, le bloc reste dans la zone", () => {
  assert.equal(clearBottom(AREA, DOCK, [{ x: 0, y: 100, width: 1000, height: 500 }], 10), 10);
});

test("stepAside : au-dessus ou à droite du bloc, au plus court", () => {
  const block = { x: 10, y: 600, width: 250, height: 200 };
  const free = { left: 0, width: 390, height: 844 };
  assert.deepEqual(stepAside({ x: 100, y: 620 }, block, free), [0, -52]);
  assert.deepEqual(stepAside({ x: 250, y: 750 }, block, free), [42, 0]);
  assert.deepEqual(stepAside({ x: 340, y: 750 }, block, free), [0, 0]);
  // Ni au-dessus ni à droite : le point reste où il est.
  assert.deepEqual(stepAside({ x: 50, y: 60 }, { ...block, y: 40, width: 380 }, free), [0, 0]);
});

test("capPadding : les marges laissent toujours de la place", () => {
  const padding = { paddingTopLeft: [40, 100], paddingBottomRight: [60, 300] };
  assert.deepEqual(capPadding({ width: 600, height: 700 }, padding), padding);
  const small = capPadding({ width: 600, height: 360 }, padding);
  assert.deepEqual(small, { paddingTopLeft: [40, 50], paddingBottomRight: [60, 150] });
  const none = capPadding({ width: 100, height: 100 }, padding);
  assert.deepEqual(none, { paddingTopLeft: [0, 0], paddingBottomRight: [0, 0] });
});
