// Le graphe en réseau, hors dessin (static/js/reseau/graph.js et years.js).

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  buildGraph,
  familyIndex,
  neighborhood,
  pathNodes,
  relatives,
  withPath,
} from "../../static/js/reseau/graph.js";
import { radiusOf, YEAR_LENGTH } from "../../static/js/reseau/years.js";
import { blendedFamily, children, person, union } from "./family.mjs";

const YEAR = 2020;
const nodeOf = (graph, id) => graph.nodes.find((node) => node.id === id);
const ids = (list) => list.map((item) => item.person.id).sort((a, b) => a - b);

test("un nœud par personne et par union, des arêtes entre nœuds présents", () => {
  const graph = buildGraph(blendedFamily(), new Map(), YEAR);
  assert.equal(graph.nodes.length, 14 + 6);
  const known = new Set(graph.nodes.map((node) => node.id));
  assert.ok(graph.links.every((link) => known.has(link.source) && known.has(link.target)));
  assert.equal(graph.links.find((link) => link.target === "p14").biological, false);
  assert.ok(nodeOf(graph, "p1").root);
});

test("un partenaire inconnu ou hors du réseau n'a pas d'arête", () => {
  const graph = buildGraph(
    { root: 1, persons: [person(1)], unions: [union(1, [1, null]), union(2, [1, 9])], filiations: [] },
    new Map(),
    YEAR,
  );
  assert.deepEqual(graph.links.map((link) => link.source), ["p1", "p1"]);
});

test("la distance au centre suit l'année de naissance", () => {
  const graph = buildGraph(blendedFamily(), new Map(), YEAR);
  near(nodeOf(graph, "p1").radius, 120 * YEAR_LENGTH);
  near(nodeOf(graph, "p2").radius, 150 * YEAR_LENGTH);
  assert.equal(radiusOf(YEAR + 5, YEAR), 0);
  // Chacun part sur son cercle.
  for (const node of graph.nodes) near(Math.hypot(node.x, node.y), node.radius, 1e-6);
});

function near(value, expected, gap = YEAR_LENGTH) {
  assert.ok(Math.abs(value - expected) <= gap, `${value} au lieu de ${expected}`);
}

test("une place déjà connue est gardée : affichée d'abord, enregistrée sinon", () => {
  const family = blendedFamily();
  family.persons[0].position = { x: 1, y: 2 };
  family.persons[1].position = { x: 3, y: 4 };
  const graph = buildGraph(family, new Map([["p1", { x: 10, y: 20 }]]), YEAR);
  assert.deepEqual([nodeOf(graph, "p1").x, nodeOf(graph, "p1").y], [10, 20]);
  assert.deepEqual([nodeOf(graph, "p2").x, nodeOf(graph, "p2").y], [3, 4]);
  assert.equal(nodeOf(graph, "p3").known, false);
  assert.ok(graph.nodes.every((node) => Number.isFinite(node.x) && Number.isFinite(node.y)));
});

test("les proches d'une personne", () => {
  const index = familyIndex(blendedFamily());
  const own = relatives(index, 1);
  assert.deepEqual(ids(own.parents), [2, 3]);
  assert.deepEqual(ids(own.partners), [10, 11]);
  assert.deepEqual(ids(own.children), [12, 13, 14]);
  assert.deepEqual(ids(own.siblings), []);
  assert.deepEqual(ids(relatives(index, 12).siblings), [13]);
});

test("le réseau proche grandit avec la portée", () => {
  const index = familyIndex(blendedFamily());
  const persons = (scope) =>
    [...neighborhood(index, 12, scope)]
      .filter((id) => id.startsWith("p"))
      .map((id) => Number(id.slice(1)))
      .sort((a, b) => a - b);
  assert.deepEqual(persons(1), [1, 10, 12, 13]);
  assert.deepEqual(persons(2), [1, 2, 3, 10, 11, 12, 13, 14]);
  assert.ok(neighborhood(index, 12, 1).has("u5"));
  assert.ok(!neighborhood(index, 12, 1).has("u6"));
});

test("un chemin ajoute au réseau les personnes qui y manquent, sans le modifier", () => {
  const network = blendedFamily();
  const path = {
    chain: [{ persons: [12] }, { persons: [1, 10] }, { persons: [20] }],
    persons: [network.persons[0], person(20)],
    unions: [network.unions[4], union(9, [20, null])],
    filiations: children(9, [12]),
  };
  const result = withPath(network, path);
  assert.equal(result.added, 1);
  assert.equal(result.network.persons.at(-1).transient, true);
  assert.equal(network.persons.length, 14);

  const inside = { ...path, persons: [network.persons[0]], unions: [], filiations: [] };
  assert.equal(withPath(network, inside).network, network);

  const { ids: onPath, around } = pathNodes(path);
  assert.deepEqual([...onPath].sort(), ["p12", "p20", "u5", "u9"]);
  assert.deepEqual([...around].sort(), ["p1", "p10"]);
});
