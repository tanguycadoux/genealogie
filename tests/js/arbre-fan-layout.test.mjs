// Disposition de l'éventail des ancêtres (static/js/arbre/fan-layout.js).

import assert from "node:assert/strict";
import { test } from "node:test";

import { layoutFan } from "../../static/js/arbre/fan-layout.js";
import { blendedFamily, children, cousinsFamily, person, union } from "./family.mjs";

const slots = (places) => places.map((place) => [place.generation, place.slot]);
const placeOf = (layout, id) => layout.cards.find((card) => card.person.id === id);

test("une place par ancêtre : père à gauche (rang pair), mère à droite", () => {
  const layout = layoutFan(blendedFamily());
  assert.equal(layout.depth, 2);
  assert.deepEqual(
    Object.fromEntries(layout.cards.map((card) => [card.person.id, [card.generation, card.slot]])),
    { 1: [0, 0], 2: [1, 0], 3: [1, 1], 4: [2, 0], 5: [2, 1], 6: [2, 2], 7: [2, 3] },
  );
  // Ni descendants, ni conjoints, ni fratrie ; les parents des grands-parents manquent.
  assert.deepEqual(slots(layout.unknown), [0, 1, 2, 3, 4, 5, 6, 7].map((slot) => [3, slot]));
});

test("chaque anneau commence où finit le précédent", () => {
  const layout = layoutFan(cousinsFamily());
  for (const card of layout.cards) {
    assert.ok(card.outer > card.inner);
    if (card.generation === 0) continue;
    const child = layout.cards.find(
      (other) => other.generation === card.generation - 1 && other.slot === Math.floor(card.slot / 2),
    );
    assert.equal(card.inner, child.outer);
  }
});

test("le nombre de générations limite les anneaux, sans case vide trompeuse", () => {
  const layout = layoutFan(blendedFamily(), { generations: 1 });
  assert.deepEqual(layout.cards.map((card) => card.person.id), [1, 2, 3]);
  assert.equal(layout.shown, 1);
  assert.equal(layout.depth, 2);
  // Les grands-parents sont connus : ils ne sont pas annoncés comme à trouver.
  assert.deepEqual(layout.unknown, []);
});

test("deux filiations : la biologique donne les parents, l'autre est signalée", () => {
  const layout = layoutFan({
    root: 1,
    persons: [person(1), ...[2, 3, 4].map((id) => person(id, { generations: [1] }))],
    unions: [union(1, [2, null]), union(2, [3, 4])],
    filiations: [...children(1, [1], "adopted"), ...children(2, [1])],
  });
  assert.deepEqual(layout.cards.map((card) => card.person.id), [1, 3, 4]);
  assert.deepEqual(
    placeOf(layout, 1).others.map(({ person: other, kind }) => [other.id, kind]),
    [[2, "adopted"]],
  );
});

test("implexe : les places en double sont des renvois", () => {
  const layout = layoutFan(cousinsFamily());
  const places = layout.cards.filter((card) => card.person.id === 8);
  assert.deepEqual(places.map((card) => card.repeat), [false, true]);
  assert.ok(places.every((card) => card.places === 2));
});

test("rayon selon la naissance : plus on est né tôt, plus on est loin", () => {
  const layout = layoutFan(blendedFamily(), { byBirth: true });
  // Le père (1870) est plus loin que la mère (1875).
  assert.ok(placeOf(layout, 2).outer > placeOf(layout, 3).outer);
  assert.equal(placeOf(layout, 2).estimated, false);
  // Naissance inconnue : estimée d'après son conjoint (1842), et signalée.
  assert.equal(placeOf(layout, 7).estimated, true);
  assert.ok(Math.abs(placeOf(layout, 7).year - 1842) <= 3);
  assert.ok(layout.rings.length > 0);
  assert.ok(layout.rings.every((ring) => ring.year % 50 === 0));
});
