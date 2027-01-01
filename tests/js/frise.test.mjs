// Barres de vie et disposition de la frise (static/js/frise/life.js et layout.js).

import assert from "node:assert/strict";
import { test } from "node:test";

import { layoutTimeline } from "../../static/js/frise/layout.js";
import { anchors, bounds, lifeBar, OPEN_YEARS, today } from "../../static/js/frise/life.js";
import { blendedFamily, cousinsFamily, date, event, person, unreadable } from "./family.mjs";

const NOW = 2020;
const bar = (who, { witnessed = [], estimated = false, anchor = 1850 } = {}) =>
  lifeBar(who, anchor, estimated, witnessed, NOW);
const near = (value, expected, gap = 0.1) =>
  assert.ok(Math.abs(value - expected) <= gap, `${value} au lieu de ${expected}`);

test("bornes : une date non interprétée n'en a pas, une date ouverte en a une", () => {
  assert.equal(bounds(unreadable), null);
  assert.equal(bounds(null), null);
  assert.equal(bounds({ ...date(1850), max: null }).max, null);
  const year = bounds(date(1850));
  near(year.min, 1850);
  near(year.max, 1851);
});

test("naissance et décès au jour près : deux extrémités nettes", () => {
  const life = bar(person(1, { born: date(1850, 3, 1), died: date(1920, 6, 15) }));
  assert.ok(life.start.sharp && life.end.sharp);
  assert.equal(life.end.status, "dated");
  near(life.top, 1850.17);
  near(life.bottom, 1920.46);
});

test("une année seule laisse une étendue possible", () => {
  const { start } = bar(person(1, { born: 1850 }));
  assert.equal(start.sharp, false);
  assert.equal(start.open, false);
  near(start.to - start.from, 1);
});

test("« avant 1850 » reste ouvert", () => {
  const { start } = bar(person(1, { born: { ...date(1850), min: null } }));
  assert.equal(start.open, true);
  near(start.to - start.from, OPEN_YEARS);
});

test("sans décès connu : en vie, jusqu'à aujourd'hui", () => {
  const life = bar(person(1, { born: 1850 }));
  assert.equal(life.end.status, "alive");
  assert.equal(life.bottom, NOW);
});

test("décès connu sans date : après le dernier moment attesté", () => {
  const life = bar(person(1, { born: 1850, died: true }), { witnessed: [1882] });
  assert.equal(life.end.status, "dead");
  assert.equal(life.end.from, 1882);
});

test("mort en bas âge, dates vagues : la barre ne s'inverse jamais", () => {
  const life = bar(person(1, { born: 1850, died: 1850 }));
  assert.ok(life.start.to <= life.end.from);
  assert.ok(life.top <= life.start.to && life.end.from <= life.bottom);
});

test("sans aucune date : la place est déduite des proches, et signalée", () => {
  const family = blendedFamily();
  const { years, estimated, undatable } = anchors(family);
  assert.deepEqual([...estimated], [7]);
  // Son mari est né en 1842, sa fille en 1875.
  assert.ok(years.get(7) >= 1842 && years.get(7) <= 1850);
  assert.equal(undatable, false);
  assert.ok(bar(family.persons[6], { estimated: true }).undated);
});

test("personne n'a de date : l'axe n'a pas de sens", () => {
  const { years, undatable } = anchors({ persons: [person(1)], unions: [], filiations: [] });
  assert.equal(undatable, true);
  assert.ok(years.has(1));
});

test("colonnes : ancêtres à gauche, descendants à droite du plus jeune au plus âgé", () => {
  const layout = layoutTimeline(blendedFamily(), { partners: true });
  const column = (id) => layout.bars.find((item) => item.person.id === id).column;
  assert.equal(layout.columns, layout.bars.length);
  assert.equal(new Set(layout.bars.map((item) => item.column)).size, layout.columns);
  assert.equal(layout.rootColumn, column(1));
  for (const ancestor of [2, 3, 4, 5, 6, 7]) assert.ok(column(ancestor) < column(1));
  assert.ok(column(1) < column(14) && column(14) < column(13) && column(13) < column(12));
  assert.ok(layout.maxYear <= today());
});

test("sans les conjoints, leurs barres disparaissent mais pas les enfants", () => {
  const ids = (partners) =>
    new Set(layoutTimeline(blendedFamily(), { partners }).bars.map((item) => item.person.id));
  assert.ok(ids(true).has(10));
  assert.ok(!ids(false).has(10));
  assert.ok(ids(false).has(12));
});

test("tout trait relie deux barres présentes, implexe compris", () => {
  for (const family of [blendedFamily(), cousinsFamily()]) {
    const { bars, childLinks, unionLinks } = layoutTimeline(family, { partners: true });
    for (const link of childLinks) {
      assert.ok(bars.includes(link.parent) && bars.includes(link.child));
      assert.ok(link.other === null || bars.includes(link.other));
    }
    for (const link of unionLinks) assert.ok(bars.includes(link.from) && bars.includes(link.to));
  }
  const places = layoutTimeline(cousinsFamily(), { partners: true }).bars.filter(
    (item) => item.person.id === 8,
  );
  assert.deepEqual(places.map((item) => item.repeat).sort(), [false, true]);
});

test("les événements datés sont des repères sur la barre, sauf naissance et décès", () => {
  const events = [event("birth", 1850), event("residence", 1875), event("occupation")];
  const life = bar(person(1, { born: 1850, events }));
  assert.deepEqual(life.marks.map((mark) => mark.event.kind), ["residence"]);
});
