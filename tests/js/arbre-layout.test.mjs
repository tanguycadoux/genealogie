// Disposition de l'arbre classique (static/js/arbre/layout.js).

import assert from "node:assert/strict";
import { test } from "node:test";

import { CARD_HEIGHT, CARD_WIDTH, layoutTree, ROW_HEIGHT } from "../../static/js/arbre/layout.js";
import { blendedFamily, children, cousinsFamily, person, union } from "./family.mjs";

const cardOf = (layout, id) => layout.cards.find((card) => card.person.id === id);

/** Les règles que tout arbre respecte, quelle que soit la famille. */
function checkDrawing(layout) {
  const { cards, childLinks, partnerLinks, bounds } = layout;
  for (const [i, a] of cards.entries()) {
    assert.ok(a.y === -a.generation * ROW_HEIGHT, "une ligne par génération");
    assert.ok(a.x - CARD_WIDTH / 2 >= bounds.minX && a.x + CARD_WIDTH / 2 <= bounds.maxX);
    assert.ok(a.y - CARD_HEIGHT / 2 >= bounds.minY && a.y + CARD_HEIGHT / 2 <= bounds.maxY);
    for (const b of cards.slice(i + 1)) {
      if (a.y !== b.y) continue;
      const names = `${a.person.id} et ${b.person.id}`;
      assert.ok(Math.abs(a.x - b.x) >= CARD_WIDTH, `cartes superposées : ${names}`);
    }
  }
  const isCard = (id, x, y) =>
    cards.some((c) => c.person.id === id && Math.abs(c.x - x) < 1e-6 && Math.abs(c.y - y) < 1e-6);
  for (const link of childLinks) {
    assert.ok(isCard(link.child, link.x2, link.y2 + CARD_HEIGHT / 2), "trait jusqu'à l'enfant");
    assert.ok(link.y1 < link.barY && link.barY < link.y2, "barre entre l'union et l'enfant");
  }
  for (const link of partnerLinks) {
    assert.ok(isCard(link.person, link.x1, link.y), "trait depuis le partenaire");
  }
}

test("une personne seule", () => {
  const layout = layoutTree({ root: 1, persons: [person(1)], unions: [], filiations: [] });
  checkDrawing(layout);
  assert.equal(layout.cards.length, 1);
  assert.equal(layout.cards[0].x, 0);
  assert.equal(layout.cards[0].role, "root");
});

test("une famille recomposée : chacun à sa place, sans chevauchement", () => {
  const layout = layoutTree(blendedFamily());
  checkDrawing(layout);
  assert.deepEqual(
    layout.cards.map((card) => card.person.id).sort((a, b) => a - b),
    [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14],
  );
  assert.equal(cardOf(layout, 1).x, 0);
  // Le père à gauche, la mère à droite ; l'autre conjoint du père du côté extérieur.
  assert.ok(cardOf(layout, 8).x < cardOf(layout, 2).x);
  assert.ok(cardOf(layout, 2).x < cardOf(layout, 3).x);
  // Les conjoints à droite, dans l'ordre des mariages ; les enfants par âge.
  assert.ok(0 < cardOf(layout, 10).x && cardOf(layout, 10).x < cardOf(layout, 11).x);
  assert.ok(cardOf(layout, 12).x < cardOf(layout, 13).x);
  // La demi-sœur, à gauche, sur la ligne de la personne centrale.
  assert.equal(cardOf(layout, 9).role, "sibling");
  assert.equal(cardOf(layout, 9).generation, 0);
  assert.ok(cardOf(layout, 9).x < 0);
});

test("la mère citée d'abord reste à droite", () => {
  const tree = {
    root: 1,
    persons: [
      person(1),
      person(2, { sex: "F", generations: [1] }),
      person(3, { sex: "M", generations: [1] }),
    ],
    unions: [union(1, [2, 3])],
    filiations: children(1, [1]),
  };
  const layout = layoutTree(tree);
  assert.ok(cardOf(layout, 3).x < cardOf(layout, 2).x);
});

test("les enfants des deux mariages partent chacun de la bonne union", () => {
  const layout = layoutTree(blendedFamily());
  const unionX = (id) => layout.unions.find((mark) => mark.union.id === id).x;
  const origin = (child) => layout.childLinks.find((link) => link.child === child);
  assert.equal(origin(12).x1, unionX(5));
  assert.equal(origin(13).x1, unionX(5));
  assert.equal(origin(14).x1, unionX(6));
  assert.equal(origin(14).kind, "adopted");
  // Le second conjoint n'est pas voisin : son union passe au-dessus des cartes.
  const second = layout.unions.find((mark) => mark.union.id === 6);
  assert.ok(second.y < -CARD_HEIGHT / 2);
});

test("un parent seul : l'enfant part de sa carte, sans point d'union", () => {
  const layout = layoutTree({
    root: 1,
    persons: [person(1), person(2, { generations: [-1] })],
    unions: [union(1, [1, null])],
    filiations: children(1, [2]),
  });
  checkDrawing(layout);
  assert.deepEqual(layout.unions, []);
  assert.equal(layout.childLinks[0].x1, 0);
  assert.equal(layout.childLinks[0].y1, CARD_HEIGHT / 2);
});

test("implexe : une carte par place, les ascendants dessinés une seule fois", () => {
  const family = cousinsFamily();
  // Un arrière-arrière-grand-parent au-dessus du couple commun.
  family.persons.push(person(10, { sex: "M", generations: [4] }));
  family.unions.push(union(5, [10, null]));
  family.filiations.push(...children(5, [8]));
  const layout = layoutTree(family);
  checkDrawing(layout);
  const places = layout.cards.filter((card) => card.person.id === 8);
  assert.equal(places.length, 2);
  assert.ok(places.every((card) => card.places === 2 && card.implex));
  assert.equal(places.filter((card) => card.repeat).length, 1);
  assert.equal(layout.cards.filter((card) => card.person.id === 10).length, 1);
});
