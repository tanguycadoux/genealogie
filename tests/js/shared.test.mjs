// Calculs et textes communs aux affichages (static/js/shared/birth-years.js et people.js).

import assert from "node:assert/strict";
import { test } from "node:test";

import { estimateBirthYears, GENERATION } from "../../static/js/shared/birth-years.js";
import { eventLine, lifeYears, shortDate, siblingLabel } from "../../static/js/shared/people.js";
import { date, event, person, unreadable } from "./family.mjs";

const estimate = (persons, families = []) =>
  estimateBirthYears(persons.map((who) => [who.id, who]), families).years;

test("une naissance connue est au milieu de ses bornes", () => {
  const between = { ...date(1850), min: "1850-01-01", max: "1860-12-31" };
  const years = estimate([person(1, { born: 1850 }), person(2, { born: between })]);
  assert.deepEqual([...years], [[1, 1850], [2, 1855]]);
});

test("une naissance inconnue est estimée de proche en proche", () => {
  const years = estimate(
    [person(1, { born: 1900 }), person(2), person(3), person(4)],
    [
      { partners: [2, 3], children: [1] },
      { partners: [4], children: [2] },
    ],
  );
  assert.equal(years.get(2), 1900 - GENERATION);
  assert.equal(years.get(3), 1900 - GENERATION);
  assert.equal(years.get(4), 1900 - 2 * GENERATION);
});

test("à défaut de proches, le décès ; sans aucun repère, rien", () => {
  const years = estimate([person(1, { died: 1910 }), person(2)]);
  assert.equal(years.get(1), 1850);
  assert.equal(years.has(2), false);
});

test("dates en bref", () => {
  assert.equal(shortDate(null), "");
  assert.equal(shortDate(unreadable), "?");
  assert.equal(shortDate({ ...date(1850), qualifier: "about", text: "vers 1850" }), "v. 1850");
  assert.equal(shortDate({ ...date(1850), qualifier: "before", text: "avant 1850" }), "av. 1850");
});

test("années de vie", () => {
  assert.equal(lifeYears(person(1)), "");
  assert.equal(lifeYears(person(1, { born: 1850, died: 1920 })), "1850 – 1920");
  assert.equal(lifeYears(person(1, { born: 1850 })), "1850 –");
  assert.equal(lifeYears(person(1, { born: 1850, died: true })), "1850 – ?");
});

test("événement et fratrie en toutes lettres", () => {
  assert.equal(eventLine(null), null);
  assert.equal(eventLine(event("baptism")), "Baptême : date inconnue");
  assert.equal(eventLine({ ...event("birth", 1850), place: { name: "Brest" } }), "Naissance : 1850, Brest");
  assert.equal(siblingLabel("half", "F"), "Demi-sœur");
  assert.equal(siblingLabel(null, "F"), null);
});
