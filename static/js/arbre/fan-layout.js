// Disposition de l'éventail des ancêtres (#69) : du contrat JSON « Tree » aux secteurs
// d'un cercle complet. Ni D3, ni DOM : des fonctions pures.
//
// Principes :
// - la personne centrale au centre, un anneau par génération : 2 puis 4, 8… places. La
//   place `slot` de la génération g a ses parents aux places 2·slot et 2·slot + 1 de la
//   génération g + 1 (père puis mère) ; l'angle part du bas et tourne dans le sens des
//   aiguilles d'une montre : côté du père à gauche, côté de la mère à droite ;
// - deux places par personne : les parents d'une seule filiation, biologique de
//   préférence, puis de nature inconnue, puis adoptive, d'accueil ou autre. Les autres
//   parents sont donnés à côté (`others`) ;
// - un parent inconnu d'une personne connue a sa case (`unknown`) ; rien au-delà ;
// - implexe : comme dans l'arbre, les ascendants d'une personne atteinte par plusieurs
//   chemins ne sont dessinés qu'à sa place la plus proche du centre ; les autres sont des
//   renvois (`repeat`) ;
// - le rayon se lit au choix en générations (des anneaux réguliers) ou en années : le
//   bord extérieur d'une personne est alors à son année de naissance (connue ou estimée,
//   comme sur le réseau), le bord intérieur au bord extérieur de son enfant, et la
//   personne centrale occupe le disque.

import { estimateBirthYears, GENERATION } from "../shared/birth-years.js";
import { indexTree } from "./layout.js";

/** Rayon du disque central. */
const CENTER = 58;
/** Épaisseur des anneaux ; les extérieurs, où le nom s'écrit en rayon, sont plus larges. */
const RING = 80;
const OUTER_RING = 96;
const OUTER_FROM = 5;
/** Rayon en années : longueur d'une année, et épaisseur au moins d'un secteur. */
const YEAR_LENGTH = 3.2;
const MIN_BAND = 48;
/** Années entre deux cercles de repère. */
const YEAR_STEP = 50;

/** Bord intérieur de l'anneau d'une génération (rayon en générations). */
const ringStart = (generation) => {
  const inner = Math.min(generation, OUTER_FROM) - 1;
  return CENTER + inner * RING + Math.max(0, generation - OUTER_FROM) * OUTER_RING;
};

/** Ordre de préférence des filiations : la première donne les parents de l'éventail. */
const KIND_RANK = { biological: 0, unknown: 1 };

/** Les deux partenaires d'une union, le père (à défaut le premier) puis la mère. */
function couple(union, persons) {
  let [father, mother] = union.partners.map((id) => (id !== null && persons.has(id) ? id : null));
  const sex = (id) => persons.get(id)?.sex;
  if (sex(father) === "F" && sex(mother) !== "F") [father, mother] = [mother, father];
  else if (sex(mother) === "M" && sex(father) !== "M") [father, mother] = [mother, father];
  return [father, mother];
}

/**
 * `tree` : l'arbre de l'API (tous les ascendants) ; `generations` : nombre d'anneaux voulu,
 * null pour tous ; `byBirth` : rayon selon l'année de naissance. Renvoie :
 * - `cards` : une par place connue, { key, person, generation, slot, role ("root" ou
 *   "lineage"), kind (filiation qui l'a placée), others (parents d'autres filiations),
 *   places, implex, repeat } ;
 * - `unknown` : les cases des parents inconnus, { key, generation, slot, child (personne),
 *   parent ("father" ou "mother") } ;
 *   Chaque place (connue ou non) a ses rayons `inner` et `outer` ; une place connue, en
 *   années, son année `year` et `estimated` si la naissance n'est pas datée ;
 * - `rings` : en années, les cercles de repère { year, radius } ; sinon vide ;
 * - `depth` : générations d'ancêtres connues ; `shown` : anneaux de personnes dessinés ;
 * - `childLinks`, `partnerLinks` : les liens montrés (pour le chemin de parenté).
 */
export function layoutFan(tree, { generations = null, byBirth = false } = {}) {
  const { root, persons, unions, parentsOf, childrenOf } = indexTree(tree);

  // Parcours complet, génération par génération (donc la place la plus proche d'abord).
  const places = [{ person: root, generation: 0, slot: 0, kind: null }];
  const expanded = new Set();
  for (let i = 0; i < places.length; i++) {
    const place = places[i];
    place.repeat = expanded.has(place.person);
    if (place.repeat) continue;
    expanded.add(place.person);
    const filiations = [...parentsOf(place.person)]
      .filter((f) => couple(unions.get(f.union), persons).some((id) => id !== null))
      .sort((a, b) => (KIND_RANK[a.kind] ?? 2) - (KIND_RANK[b.kind] ?? 2) || a.union - b.union);
    const [main, ...rest] = filiations;
    place.main = main ?? null;
    place.parents = main ? couple(unions.get(main.union), persons) : [null, null];
    place.others = rest
      .flatMap((f) => couple(unions.get(f.union), persons).map((id) => ({ id, kind: f.kind })))
      .filter(({ id }) => id !== null && !place.parents.includes(id))
      .map(({ id, kind }) => ({ person: persons.get(id), kind }));
    place.parents.forEach((id, side) => {
      if (id === null) return;
      places.push({
        person: id,
        generation: place.generation + 1,
        slot: 2 * place.slot + side,
        kind: main.kind,
      });
    });
  }

  const depth = places.at(-1).generation;
  const shown = generations === null ? depth : Math.min(generations, depth);
  const visible = places.filter((place) => place.generation <= shown);

  const count = new Map();
  for (const place of visible) count.set(place.person, (count.get(place.person) ?? 0) + 1);

  const cards = [];
  const unknown = [];
  const childLinks = [];
  const partnerLinks = [];
  for (const place of visible) {
    const person = persons.get(place.person);
    cards.push({
      key: `${place.generation}:${place.slot}`,
      person,
      generation: place.generation,
      slot: place.slot,
      role: place.generation === 0 ? "root" : "lineage",
      kind: place.kind,
      others: place.others ?? [],
      places: count.get(place.person),
      implex: count.get(place.person) > 1 || Boolean(person.implex),
      repeat: place.repeat,
    });
    if (place.repeat) continue;
    // Au dernier anneau choisi, les parents ne sont montrés que s'il n'y a plus personne
    // de connu au-delà : les cases vides disent alors ce qui reste à trouver.
    if (place.generation >= shown && shown < depth) continue;
    place.parents.forEach((id, side) => {
      if (id === null) {
        unknown.push({
          key: `${place.generation + 1}:${2 * place.slot + side}`,
          generation: place.generation + 1,
          slot: 2 * place.slot + side,
          child: person,
          parent: side === 0 ? "father" : "mother",
        });
      } else if (place.generation < shown) {
        partnerLinks.push({ union: place.main.union, person: id });
      }
    });
    if (place.main && place.generation < shown) {
      childLinks.push({ union: place.main.union, child: place.person });
    }
  }
  const rings = byBirth
    ? placeByBirth(tree, cards, unknown, persons, unions, childrenOf)
    : placeByGeneration(cards, unknown);
  return { cards, unknown, rings, childLinks, partnerLinks, depth, shown };
}

/** Rayons des places : un anneau régulier par génération. */
function placeByGeneration(cards, unknown) {
  for (const place of [...cards, ...unknown]) {
    const { generation } = place;
    place.inner = generation ? ringStart(generation) : 0;
    place.outer = ringStart(generation + 1);
  }
  return [];
}

/** La place de l'enfant de cette place. */
const childKey = ({ generation, slot }) => `${generation - 1}:${Math.floor(slot / 2)}`;

/** Rayons des places selon les années de naissance ; renvoie les cercles de repère. */
function placeByBirth(tree, cards, unknown, persons, unions, childrenOf) {
  const families = [...unions.values()].map((union) => ({
    partners: union.partners.filter((id) => persons.has(id)),
    children: childrenOf(union.id).map((filiation) => filiation.child),
  }));
  const { years } = estimateBirthYears(persons, families);
  const rootYear = years.get(tree.root) ?? new Date().getFullYear() - GENERATION;
  const radiusOf = (year) => CENTER + (rootYear - year) * YEAR_LENGTH;

  const byKey = new Map();
  // Les places sont données génération par génération : l'enfant est déjà placé.
  for (const card of cards) {
    const child = byKey.get(childKey(card));
    const born = persons.get(card.person.id).birth?.date;
    card.estimated = !born?.min && !born?.max;
    card.year = Math.round(years.get(card.person.id) ?? (child?.year ?? rootYear) - GENERATION);
    card.inner = child ? child.outer : 0;
    card.outer = child ? Math.max(radiusOf(card.year), child.outer + MIN_BAND) : CENTER;
    byKey.set(card.key, card);
  }
  for (const place of unknown) {
    place.inner = byKey.get(childKey(place)).outer;
    place.outer = place.inner + GENERATION * YEAR_LENGTH;
  }

  const limit = Math.max(...[...cards, ...unknown].map((place) => place.outer));
  const rings = [];
  for (let year = Math.floor((rootYear - 1) / YEAR_STEP) * YEAR_STEP; ; year -= YEAR_STEP) {
    if (radiusOf(year) > limit) return rings;
    rings.push({ year, radius: radiusOf(year) });
  }
}
