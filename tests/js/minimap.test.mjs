// La géométrie de la vue d'ensemble : repères, passage à la vignette, cadre, place.

import assert from "node:assert/strict";
import test from "node:test";

import {
  boundsOf,
  cornerPlace,
  frameRect,
  marksTouch,
  overlaps,
  projection,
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

test("le cadre est coupé aux bords et reste visible, même loin du dessin", () => {
  assert.deepEqual(frameRect(view, { x: -100, y: -100, width: 500, height: 500 }, SIZE), {
    x: 0,
    y: 0,
    width: 200,
    height: 100,
  });
  assert.deepEqual(frameRect(view, { x: 900, y: -900, width: 50, height: 50 }, SIZE), {
    x: 194,
    y: 0,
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
const BOX = { width: 200, height: 150 };

test("en bas à droite quand la place est libre", () => {
  const panelAbove = { x: 680, y: 10, width: 300, height: 200 };
  assert.deepEqual(cornerPlace(AREA, BOX, [panelAbove], 10), { right: 10, bottom: 10 });
});

test("à gauche d'un panneau qui descend jusqu'en bas", () => {
  const panel = { x: 680, y: 10, width: 310, height: 580 };
  assert.deepEqual(cornerPlace(AREA, BOX, [panel], 10), { right: 330, bottom: 10 });
});

test("au-dessus d'une feuille en bas d'écran, et de l'attribution", () => {
  assert.deepEqual(cornerPlace(AREA, BOX, [{ x: 0, y: 400, width: 1000, height: 200 }], 10), {
    right: 10,
    bottom: 210,
  });
  assert.deepEqual(cornerPlace(AREA, BOX, [{ x: 770, y: 584, width: 230, height: 16 }], 10), {
    right: 10,
    bottom: 26,
  });
});

test("plusieurs obstacles : l'attribution puis la légende qui prend toute la largeur", () => {
  const obstacles = [
    { x: 180, y: 780, width: 210, height: 16 },
    { x: 12, y: 640, width: 366, height: 120 },
  ];
  const { right, bottom } = cornerPlace({ width: 390, height: 796 }, { width: 170, height: 46 }, obstacles, 12);
  assert.equal(right, 12);
  assert.equal(bottom, 796 - 640 + 12);
});
