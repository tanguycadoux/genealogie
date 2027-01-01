// Lieux et migrations de la carte (static/js/carte/places.js et journeys.js).

import assert from "node:assert/strict";
import { test } from "node:test";

import { births, journeys, snapshot, yearRange } from "../../static/js/carte/journeys.js";
import { placesOfPersons, placesWithEvents } from "../../static/js/carte/places.js";
import { date, person, union } from "./family.mjs";

const BREST = { id: 1, name: "Brest" };
const PARIS = { id: 2, name: "Paris" };
const LYON = { id: 3, name: "Lyon" };

/** Jean (1, né à Brest en 1850, mort à Lyon en 1910), marié à Paris en 1880 avec Anne (2) ;
 * leur fils Paul (3), né à Lyon en 1885, sans décès connu. */
function family() {
  const at = (id, kind, place, year, { who = null, couple = null, participants = [] } = {}) => ({
    id,
    kind,
    located_at: place.id,
    date: year === null ? null : date(year),
    person: who,
    union: couple,
    participants,
  });
  return {
    places: [BREST, PARIS, LYON],
    persons: [
      person(1, { born: 1850, died: 1910 }),
      person(2, { born: true }),
      person(3, { born: 1885 }),
    ],
    unions: [union(1, [1, 2])],
    events: [
      at(1, "birth", BREST, 1850, { who: 1 }),
      at(2, "marriage", PARIS, 1880, {
        couple: 1,
        participants: [{ person: 3, role: "witness", description: "" }],
      }),
      at(3, "birth", LYON, 1885, { who: 3 }),
      at(4, "death", LYON, 1910, { who: 1 }),
      at(5, "burial", BREST, 1910, { who: 1 }),
      at(6, "birth", BREST, null, { who: 2 }),
    ],
    filiations: [{ child: 3, parents: [1, 2], kind: "biological" }],
  };
}

const journeysOf = (data) => journeys(placesWithEvents(data), 2020);
const names = (steps) => steps.map((step) => step.place.name);

test("les événements par lieu, avec leurs sujets et leurs participants", () => {
  const [brest, paris] = placesWithEvents(family());
  assert.deepEqual(brest.events.map((event) => event.id), [1, 5, 6]);
  const [marriage] = paris.events;
  assert.deepEqual(marriage.subjects.map((subject) => subject.id), [1, 2]);
  assert.deepEqual(marriage.others.map((other) => other.role), ["témoin"]);
});

test("les seuls lieux de quelques personnes", () => {
  const list = placesOfPersons(family(), new Set([2]));
  assert.deepEqual(list.map(({ place }) => place.name), ["Brest", "Paris"]);
  assert.deepEqual(list[0].events.map((event) => event.id), [6]);
});

test("un parcours suit la vie, sans l'inhumation", () => {
  const [jean, anne, paul] = [1, 2, 3].map((id) =>
    journeysOf(family()).find((journey) => journey.person.id === id),
  );
  assert.deepEqual(names(jean.steps), ["Brest", "Paris", "Lyon"]);
  assert.deepEqual([jean.from, jean.to], [1850, 1910]);
  // Naissance sans date : en premier, malgré tout.
  assert.deepEqual(names(anne.steps), ["Brest", "Paris"]);
  // Sans décès connu : plus placé au-delà de 100 ans.
  assert.deepEqual([paul.from, paul.to], [1885, 1985]);
});

test("les années couvertes", () => {
  assert.deepEqual(yearRange(journeysOf(family())), { min: 1850, max: 1985 });
  assert.equal(yearRange([]), null);
});

test("du dernier lieu des parents à la naissance de l'enfant", () => {
  const data = family();
  const links = births(journeysOf(data), data.filiations);
  assert.deepEqual(
    links.map((link) => [link.parent.id, link.from.name, link.to.name, link.year]),
    [[1, "Paris", "Lyon", 1885], [2, "Paris", "Lyon", 1885]],
  );
  const adopted = data.filiations.map((filiation) => ({ ...filiation, kind: "adopted" }));
  assert.deepEqual(births(journeysOf(data), adopted), []);
});

test("toute la période : tous les trajets ; une année : qui est où", () => {
  const list = journeysOf(family());
  const whole = snapshot(list, null, 1);
  assert.equal(whole.people, 3);
  assert.equal(whole.moveCount, 3);
  assert.deepEqual(
    whole.moves.map((move) => [move.from.name, move.to.name, move.list.length, move.root]),
    [["Brest", "Paris", 2, true], ["Paris", "Lyon", 1, true]],
  );

  const in1882 = snapshot(list, 1882, 1);
  const there = Object.fromEntries(in1882.places.map(({ place, people }) => [place.name, people]));
  assert.deepEqual(there, { Brest: 0, Paris: 2 });
  assert.ok(in1882.moves.every((move) => move.recent));

  // En 1950, Jean n'est plus là ; Anne et Paul, sans décès connu, y sont encore.
  assert.equal(snapshot(list, 1950, 1).people, 2);
});
